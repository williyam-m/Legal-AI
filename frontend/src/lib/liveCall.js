// Live voice with the call assistant: the microphone is streamed as 16 kHz PCM over a WebSocket,
// the server finds where speech starts and stops, sends live captions, and speaks the reply back
// sentence by sentence. Talking over the reply interrupts it.
import { getToken, refreshSession } from './api'

const TARGET_RATE = 16000
const FRAME = 1600 // 100 ms of audio per message

// Runs on the audio thread: downmix, low-pass by averaging, resample to 16 kHz and pack 16-bit PCM.
const WORKLET = `
class Pcm16Capture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.ratio = sampleRate / ${TARGET_RATE}
    this.buf = new Int16Array(${FRAME})
    this.n = 0; this.pos = 0; this.acc = 0; this.accN = 0; this.sq = 0
  }
  process(inputs) {
    const input = inputs[0]
    if (!input || !input[0]) return true
    const ch = input[0]
    for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i]; this.accN++; this.pos += 1
      if (this.pos < this.ratio) continue
      this.pos -= this.ratio
      let s = this.acc / this.accN
      this.acc = 0; this.accN = 0
      s = s > 1 ? 1 : s < -1 ? -1 : s
      this.sq += s * s
      this.buf[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff
      if (this.n === this.buf.length) {
        const rms = Math.sqrt(this.sq / this.n)
        this.port.postMessage({ pcm: this.buf.buffer, rms }, [this.buf.buffer])
        this.buf = new Int16Array(${FRAME}); this.n = 0; this.sq = 0
      }
    }
    return true
  }
}
registerProcessor('pcm16-capture', Pcm16Capture)
`

export const liveVoiceSupported = () => typeof window !== 'undefined'
  && typeof WebSocket !== 'undefined'
  && !!navigator.mediaDevices?.getUserMedia
  && !!(window.AudioContext || window.webkitAudioContext)

const speechLang = (language) => ({ ta: 'ta-IN', hi: 'hi-IN', te: 'te-IN', kn: 'kn-IN', ml: 'ml-IN', bn: 'bn-IN', mr: 'mr-IN', gu: 'gu-IN' }[language] || 'en-IN')

/**
 * new LiveVoiceSession({ callId, onEvent, onLevel })
 * onEvent(type, data) receives every server event plus: 'open', 'playing' {on}, 'closed' {code, reason}.
 */
export class LiveVoiceSession {
  constructor({ callId, onEvent, onLevel }) {
    this.callId = callId
    this.onEvent = onEvent || (() => {})
    this.onLevel = onLevel || (() => {})
    this.ws = null
    this.ready = false
    this.closed = false
    this.ended = false
    this.muted = false
    this.retries = 0
    this.authRetried = false
    // capture
    this.stream = null
    this.ctx = null
    this.node = null
    this.source = null
    // playback
    this.gen = 0
    this.queue = []
    this.pumping = false
    this.playing = false
    this.current = null
    this.currentDone = null
  }

  /* ------------------------------------------------------------ connection */
  async start() {
    try {
      await this.openMic()
    } catch {
      this.releaseMic()
      this.onEvent('mic-unavailable', {}) // still connect: typed lines get spoken replies
    }
    this.connect()
  }

  get hasMic() { return !!this.stream }

  connect() {
    if (this.closed) return
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${window.location.host}/api/calls/${this.callId}/live`)
    ws.binaryType = 'arraybuffer'
    this.ws = ws
    ws.onopen = async () => {
      let token = getToken()
      if (!token) token = (await refreshSession())?.access_token || getToken()
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'auth', token }))
    }
    ws.onmessage = (e) => {
      if (typeof e.data !== 'string') return
      let msg
      try { msg = JSON.parse(e.data) } catch { return }
      this.handle(msg)
    }
    ws.onclose = async (e) => {
      if (this.ws !== ws) return
      this.ws = null
      const wasReady = this.ready
      this.ready = false
      if (this.closed || this.ended) return
      if (e.code === 4401 && !this.authRetried) { // expired token: refresh once and try again
        this.authRetried = true
        await refreshSession()
        this.connect()
        return
      }
      if (wasReady && e.code < 4000 && this.retries < 2) { // network blip mid-call: reconnect
        this.retries += 1
        this.stopPlayback()
        setTimeout(() => this.connect(), 600 * this.retries)
        this.onEvent('reconnecting', {})
        return
      }
      this.onEvent('closed', { code: e.code, reason: e.reason, wasReady })
    }
  }

  send(obj) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) { this.ws.send(JSON.stringify(obj)); return true }
    return false
  }

  handle(msg) {
    switch (msg.type) {
      case 'ready':
        this.ready = true
        this.send({ type: 'start' })
        this.onEvent('open', msg)
        return
      case 'audio':
        this.enqueue(msg)
        break
      case 'reply':
        if (msg.gen > this.gen) { this.stopPlayback(); this.gen = msg.gen }
        break
      case 'interrupt':
        this.stopPlayback()
        break
      case 'ended':
        this.ended = true
        break
      default:
        break
    }
    this.onEvent(msg.type, msg)
  }

  /* ------------------------------------------------------------ microphone */
  async openMic() {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    })
    const Ctx = window.AudioContext || window.webkitAudioContext
    this.ctx = new Ctx()
    if (this.ctx.state === 'suspended') await this.ctx.resume().catch(() => {})
    this.source = this.ctx.createMediaStreamSource(this.stream)
    let worklet = false
    if (this.ctx.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }))
      try {
        await this.ctx.audioWorklet.addModule(url)
        worklet = true
      } catch { /* fall back below */ } finally {
        URL.revokeObjectURL(url)
      }
    }
    if (worklet) {
      this.node = new AudioWorkletNode(this.ctx, 'pcm16-capture')
      this.node.port.onmessage = (e) => this.onFrame(e.data.pcm, e.data.rms)
      this.source.connect(this.node)
      // Keep the graph pulling audio without making it audible.
      const sink = this.ctx.createGain()
      sink.gain.value = 0
      this.node.connect(sink).connect(this.ctx.destination)
    } else {
      this.node = this.legacyCapture()
    }
  }

  // Older browsers without AudioWorklet.
  legacyCapture() {
    const proc = this.ctx.createScriptProcessor(4096, 1, 1)
    const ratio = this.ctx.sampleRate / TARGET_RATE
    let buf = new Int16Array(FRAME)
    let n = 0, pos = 0, acc = 0, accN = 0, sq = 0
    proc.onaudioprocess = (e) => {
      const ch = e.inputBuffer.getChannelData(0)
      for (let i = 0; i < ch.length; i++) {
        acc += ch[i]; accN++; pos += 1
        if (pos < ratio) continue
        pos -= ratio
        let s = acc / accN
        acc = 0; accN = 0
        s = s > 1 ? 1 : s < -1 ? -1 : s
        sq += s * s
        buf[n++] = s < 0 ? s * 0x8000 : s * 0x7fff
        if (n === buf.length) {
          this.onFrame(buf.buffer, Math.sqrt(sq / n))
          buf = new Int16Array(FRAME); n = 0; sq = 0
        }
      }
    }
    this.source.connect(proc)
    const sink = this.ctx.createGain()
    sink.gain.value = 0
    proc.connect(sink).connect(this.ctx.destination)
    return proc
  }

  onFrame(pcm, rms) {
    this.onLevel(this.muted ? 0 : Math.min(1, rms * 9))
    if (this.muted || !this.ready || this.ended) return
    if (this.ws && this.ws.readyState === WebSocket.OPEN && this.ws.bufferedAmount < 256 * 1024) this.ws.send(pcm)
  }

  setMuted(on) {
    this.muted = on
    this.stream?.getAudioTracks().forEach((t) => { t.enabled = !on })
    if (on) this.send({ type: 'flush' }) // finish whatever was being said
  }

  /* ------------------------------------------------------------ talking */
  sendText(text) {
    const said = (text || '').trim()
    if (!said) return false
    this.stopPlayback()
    return this.send({ type: 'text', text: said })
  }

  doneSpeaking() { this.send({ type: 'flush' }) }

  interrupt() {
    this.stopPlayback()
    this.send({ type: 'interrupt' })
  }

  /* ------------------------------------------------------------ playback */
  setPlaying(on) {
    if (this.playing === on) return
    this.playing = on
    this.send({ type: 'playback', playing: on })
    this.onEvent('playing', { on })
  }

  enqueue(msg) {
    if (msg.gen < this.gen) return
    if (msg.gen > this.gen) { this.stopPlayback(); this.gen = msg.gen }
    this.queue.push(msg)
    this.pump()
  }

  async pump() {
    if (this.pumping) return
    this.pumping = true
    this.setPlaying(true)
    try {
      while (this.queue.length && !this.closed) {
        const m = this.queue.shift()
        if (m.gen !== this.gen) continue
        await this.playOne(m)
      }
    } finally {
      this.pumping = false
      this.setPlaying(false)
    }
  }

  // Emits 'say' {gen, seq, text, frac} while a sentence plays, so captions can follow the voice word by word.
  playOne(m) {
    return new Promise((resolve) => {
      let finished = false
      const say = (frac) => this.onEvent('say', { gen: m.gen, seq: m.seq, text: m.text || '', frac })
      const done = () => {
        if (finished) return
        finished = true
        this.current = null
        this.currentDone = null
        if (m.gen === this.gen) say(1)
        resolve()
      }
      this.currentDone = done
      say(0)
      if (m.data) {
        const audio = new Audio(`data:audio/wav;base64,${m.data}`)
        this.current = audio
        audio.ontimeupdate = () => { if (audio.duration > 0) say(Math.min(1, audio.currentTime / audio.duration)) }
        audio.onended = done
        audio.onerror = done
        audio.play().catch(done)
      } else if ('speechSynthesis' in window && m.text) {
        const u = new SpeechSynthesisUtterance(m.text)
        u.lang = speechLang(m.language)
        u.onboundary = (e) => say(Math.min(1, (e.charIndex || 0) / m.text.length))
        u.onend = done
        u.onerror = done
        this.current = { pause: () => window.speechSynthesis.cancel() }
        window.speechSynthesis.speak(u)
      } else {
        done()
      }
    })
  }

  stopPlayback() {
    this.queue = []
    const cur = this.current
    if (cur) { try { cur.pause(); if (cur.src !== undefined) cur.src = '' } catch { /* already stopped */ } }
    this.currentDone?.()
  }

  /* ------------------------------------------------------------ teardown */
  close() {
    if (this.closed) return
    this.closed = true
    this.stopPlayback()
    const ws = this.ws
    this.ws = null
    try { ws?.close(1000) } catch { /* already closed */ }
    this.releaseMic()
  }

  releaseMic() {
    try { this.node?.disconnect(); this.source?.disconnect() } catch { /* */ }
    if (this.node?.port) this.node.port.onmessage = null
    if (this.node && 'onaudioprocess' in this.node) this.node.onaudioprocess = null
    this.stream?.getTracks().forEach((t) => t.stop())
    this.ctx?.close().catch(() => {})
    this.stream = null
    this.ctx = null
    this.node = null
    this.source = null
  }
}
