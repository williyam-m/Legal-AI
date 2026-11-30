/* Voice calls: peer-to-peer audio (with relay fallback), incoming-call alerts and assistant-handled calls. */
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { Bot, Keyboard, Mic, MicOff, Phone, PhoneOff, Send } from 'lucide-react'
import { api } from '../lib/api'
import { rt, useEvent } from '../lib/realtime'
import { duration } from '../lib/format'
import { playBase64, stopSpeaking, useRecorder } from '../lib/voice'
import { Avatar, useToast } from './ui'

const CallContext = createContext(null)
export const useCalls = () => useContext(CallContext)

/* -------- ringtone (generated, no audio files) -------- */
function useRingtone(active, pattern = 'ring') {
  useEffect(() => {
    if (!active) return undefined
    let ctx
    try { ctx = new AudioContext() } catch { return undefined }
    const beep = () => {
      const tones = pattern === 'ring' ? [0, 0.35] : [0]
      for (const at of tones) {
        const osc = ctx.createOscillator()
        const gain = ctx.createGain()
        osc.frequency.value = pattern === 'ring' ? 440 : 425
        gain.gain.setValueAtTime(0.0001, ctx.currentTime + at)
        gain.gain.exponentialRampToValueAtTime(0.08, ctx.currentTime + at + 0.02)
        gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + at + 0.3)
        osc.connect(gain).connect(ctx.destination)
        osc.start(ctx.currentTime + at)
        osc.stop(ctx.currentTime + at + 0.32)
      }
    }
    beep()
    const t = setInterval(beep, pattern === 'ring' ? 2200 : 3000)
    return () => { clearInterval(t); ctx.close().catch(() => {}) }
  }, [active, pattern])
}

/* -------- peer connection -------- */
class Peer {
  constructor(callId, iceServers, onRemote, onState) {
    this.callId = callId
    this.pending = []
    this.pc = new RTCPeerConnection({ iceServers })
    this.pc.onicecandidate = (e) => { if (e.candidate) this.signal({ type: 'ice', candidate: e.candidate.toJSON() }) }
    this.pc.ontrack = (e) => onRemote(e.streams[0])
    this.pc.onconnectionstatechange = () => onState(this.pc.connectionState)
  }
  signal(data) { rt.send({ type: 'call.signal', call_id: this.callId, data }) }
  addStream(stream) { stream.getTracks().forEach((t) => this.pc.addTrack(t, stream)) }
  async offer() {
    const offer = await this.pc.createOffer({ offerToReceiveAudio: true })
    await this.pc.setLocalDescription(offer)
    this.signal({ type: 'offer', sdp: offer.sdp })
  }
  async handle(data) {
    if (data.type === 'offer') {
      await this.pc.setRemoteDescription({ type: 'offer', sdp: data.sdp })
      await this.flush()
      const answer = await this.pc.createAnswer()
      await this.pc.setLocalDescription(answer)
      this.signal({ type: 'answer', sdp: answer.sdp })
    } else if (data.type === 'answer') {
      await this.pc.setRemoteDescription({ type: 'answer', sdp: data.sdp })
      await this.flush()
    } else if (data.type === 'ice' && data.candidate) {
      if (this.pc.remoteDescription) await this.pc.addIceCandidate(data.candidate).catch(() => {})
      else this.pending.push(data.candidate)
    } else if (data.type === 'ready') {
      await this.offer()
    }
  }
  async flush() { for (const c of this.pending.splice(0)) await this.pc.addIceCandidate(c).catch(() => {}) }
  close() { try { this.pc.close() } catch { /* already closed */ } }
}

export function CallProvider({ children }) {
  const toast = useToast()
  const [call, setCall] = useState(null)          // active or outgoing call
  const [incoming, setIncoming] = useState(null)  // ringing call for me
  const [phase, setPhase] = useState('idle')      // idle | calling | connecting | live | assistant | ended
  const [muted, setMuted] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const peer = useRef(null)
  const local = useRef(null)
  const remoteAudio = useRef(null)
  const startedAt = useRef(null)
  const callRef = useRef(null)
  callRef.current = call

  const cleanup = useCallback((message) => {
    peer.current?.close(); peer.current = null; peerPromise.current = null
    local.current?.getTracks().forEach((t) => t.stop()); local.current = null
    if (remoteAudio.current) remoteAudio.current.srcObject = null
    stopSpeaking()
    startedAt.current = null
    setMuted(false)
    setPhase((p) => (p === 'idle' ? 'idle' : 'ended'))
    setTimeout(() => { setCall(null); setPhase('idle'); setElapsed(0) }, message ? 1600 : 0)
    if (message) toast(message)
  }, [toast])

  useEffect(() => {
    if (phase !== 'live' && phase !== 'assistant') return undefined
    startedAt.current = startedAt.current || Date.now()
    const t = setInterval(() => setElapsed(Math.round((Date.now() - startedAt.current) / 1000)), 500)
    return () => clearInterval(t)
  }, [phase])

  const getMic = async () => {
    if (local.current) return local.current
    local.current = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    return local.current
  }

  const peerPromise = useRef(null)
  const ensurePeer = (c) => {
    if (!peerPromise.current) peerPromise.current = makePeer(c).catch((e) => { peerPromise.current = null; throw e })
    return peerPromise.current
  }

  const makePeer = async (c) => {
    const { ice_servers: iceServers } = await api('/calls/ice')
    const p = new Peer(c.id, iceServers, (stream) => {
      if (remoteAudio.current) { remoteAudio.current.srcObject = stream; remoteAudio.current.play().catch(() => {}) }
    }, (state) => {
      if (state === 'connected') setPhase('live')
      if (state === 'failed') { toast('The connection dropped.', { error: true }); hangup() } // eslint-disable-line no-use-before-define
    })
    p.addStream(await getMic())
    peer.current = p
    return p
  }

  const start = async (conversationId) => {
    if (callRef.current) { toast("You're already on a call."); return }
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Calls need microphone access, which this browser does not allow.')
      const c = await api('/calls', { method: 'POST', body: { conversation_id: conversationId } })
      setCall(c)
      if (c.handled_by === 'assistant' && c.status === 'active') setPhase('assistant')
      else { setPhase('calling'); getMic().catch(() => {}) }
    } catch (e) {
      toast(e.message, { error: true })
    }
  }

  const accept = async () => {
    const c = incoming
    setIncoming(null)
    try {
      const updated = await api(`/calls/${c.id}/accept`, { method: 'POST' })
      setCall(updated)
      if (updated.handled_by === 'assistant') { setPhase('assistant'); return }
      setPhase('connecting')
      const p = await ensurePeer(updated)
      p.signal({ type: 'ready' }) // caller creates the offer once we're ready
    } catch (e) {
      toast(e.message, { error: true })
      cleanup()
    }
  }

  const decline = async () => {
    const c = incoming
    setIncoming(null)
    await api(`/calls/${c.id}/decline`, { method: 'POST' }).catch(() => {})
  }

  const hangup = async () => {
    const c = callRef.current
    if (!c) return
    cleanup()
    await api(`/calls/${c.id}/end`, { method: 'POST', body: {} }).catch(() => {})
  }

  const toAssistant = async () => {
    const c = callRef.current
    if (!c) return
    const updated = await api(`/calls/${c.id}/assistant`, { method: 'POST' }).catch((e) => { toast(e.message, { error: true }); return null })
    if (updated?.handled_by === 'assistant') { setCall(updated); setPhase('assistant') }
  }

  const toggleMute = () => {
    const next = !muted
    local.current?.getAudioTracks().forEach((t) => { t.enabled = !next })
    setMuted(next)
  }

  /* -------- live events -------- */
  useEvent('call.incoming', (c) => {
    if (callRef.current) { api(`/calls/${c.id}/decline`, { method: 'POST' }).catch(() => {}); return }
    setIncoming(c)
  })
  useEvent('call.accepted', async (c) => {
    if (callRef.current?.id !== c.id) return
    setCall(c)
    setPhase('connecting')
    await ensurePeer(c).catch(() => {})
  })
  useEvent('call.assistant', (c) => {
    if (callRef.current?.id !== c.id) return
    setCall(c)
    peer.current?.close(); peer.current = null; peerPromise.current = null
    setPhase('assistant')
  })
  useEvent('call.ended', (c) => {
    if (incoming?.id === c.id) setIncoming(null)
    if (callRef.current?.id === c.id && phase !== 'assistant') {
      const msg = c.status === 'declined' ? 'Call declined' : c.status === 'missed' || c.status === 'no_answer' ? 'No answer' : 'Call ended'
      cleanup(msg)
    } else if (callRef.current?.id === c.id) cleanup('Call ended')
  })
  useEvent('call.signal', async ({ call_id: id, data }) => {
    if (callRef.current?.id !== id) return
    try {
      const p = await ensurePeer(callRef.current)
      await p.handle(data)
    } catch (e) { console.error(e) }
  })

  useRingtone(!!incoming, 'ring')
  useRingtone(phase === 'calling', 'back')

  const value = { start, call, phase }
  return (
    <CallContext.Provider value={value}>
      {children}
      <audio ref={remoteAudio} autoPlay playsInline />
      {incoming && !call && <IncomingCall call={incoming} onAccept={accept} onDecline={decline} />}
      {call && phase !== 'idle' && (
        phase === 'assistant'
          ? <AssistantCall call={call} elapsed={elapsed} onEnd={hangup} />
          : <CallScreen call={call} phase={phase} elapsed={elapsed} muted={muted}
              onMute={toggleMute} onEnd={hangup} onAssistant={toAssistant} />
      )}
    </CallContext.Provider>
  )
}

function IncomingCall({ call, onAccept, onDecline }) {
  const assistant = call.direction === 'assistant_outbound'
  return (
    <div className="incoming-card" role="alertdialog" aria-label="Incoming call">
      <div className="row gap-12">
        <span className="pulse-ring"><Avatar name={assistant ? call.assistant_name : call.other?.name} initials={assistant ? undefined : call.other?.initials} size="lg" /></span>
        <div className="grow">
          <div className="tiny" style={{ opacity: 0.7 }}>{assistant ? 'Reminder call' : 'Incoming call'}</div>
          <b style={{ fontSize: 16 }}>{assistant ? `${call.assistant_name}` : call.other?.name}</b>
          {assistant && <div className="tiny" style={{ opacity: 0.7 }}>on behalf of {call.other?.name}</div>}
        </div>
      </div>
      <div className="row mt-16 gap-12">
        <button className="btn btn-block" style={{ background: 'transparent', color: 'inherit', borderColor: 'currentColor' }} onClick={onDecline}><PhoneOff />Decline</button>
        <button className="btn btn-block" style={{ background: 'var(--invert-fg)', color: 'var(--invert-bg)', borderColor: 'var(--invert-fg)' }} onClick={onAccept}><Phone />Answer</button>
      </div>
    </div>
  )
}

function CallScreen({ call, phase, elapsed, muted, onMute, onEnd, onAssistant }) {
  const fallback = call.assistant_fallback && call.direction === 'client_to_lawyer' && !call.incoming
  const status = phase === 'calling' ? 'Ringing…' : phase === 'connecting' ? 'Connecting…' : phase === 'ended' ? 'Call ended' : duration(elapsed)
  return (
    <div className="call-overlay" role="dialog" aria-label="Call">
      <span className={phase === 'calling' ? 'pulse-ring' : ''}><Avatar name={call.other?.name} initials={call.other?.initials} size="xl" /></span>
      <div>
        <div className="who">{call.other?.name}</div>
        <div className="state mt-4">{status}</div>
      </div>
      {phase === 'calling' && fallback && (
        <p className="state" style={{ maxWidth: 360 }}>If they don't pick up in {call.ring_seconds}s, {call.assistant_name} will take your call.</p>
      )}
      <div className="call-actions mt-24">
        {phase !== 'calling' && (
          <div><button className={`call-btn ${muted ? 'on' : ''}`} onClick={onMute} aria-label={muted ? 'Unmute' : 'Mute'}>{muted ? <MicOff /> : <Mic />}</button><div className="call-label">{muted ? 'Unmute' : 'Mute'}</div></div>
        )}
        {phase === 'calling' && fallback && (
          <div><button className="call-btn" onClick={onAssistant} aria-label="Talk to the assistant"><Bot /></button><div className="call-label">Assistant</div></div>
        )}
        <div><button className="call-btn solid" onClick={onEnd} aria-label="End call"><PhoneOff /></button><div className="call-label">End</div></div>
      </div>
    </div>
  )
}

/* -------- a call answered by the lawyer's assistant: speak, it listens, it answers aloud -------- */
function AssistantCall({ call, elapsed, onEnd }) {
  const toast = useToast()
  const [lines, setLines] = useState([])
  const [mode, setMode] = useState('starting') // starting | speaking | listening | thinking | ended
  const [typing, setTyping] = useState(false)
  const [text, setText] = useState('')
  const rec = useRecorder({ maxSeconds: 30 })
  const vad = useRef({ heard: false, lastLoud: 0, startedAt: 0 })
  const alive = useRef(true)
  const scroller = useRef(null)

  const started = useRef(null)
  useEffect(() => { scroller.current?.scrollTo({ top: 1e6, behavior: 'smooth' }) }, [lines])
  useEffect(() => {
    alive.current = true // re-arm after a remount
    return () => { alive.current = false; rec.cancel(); stopSpeaking() }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const say = async (result) => {
    if (!alive.current) return
    setLines((xs) => [...xs, ...(result.heard ? [{ who: 'me', text: result.heard }] : []), { who: 'bot', text: result.reply }])
    setMode('speaking')
    await playBase64(result.audio)
    if (!alive.current) return
    if (result.end_call) { setMode('ended'); setTimeout(onEnd, 1200); return }
    listen()
  }

  const listen = async () => {
    if (!alive.current || typing) { setMode('listening'); return }
    try {
      await rec.start()
      vad.current = { heard: false, lastLoud: Date.now(), startedAt: Date.now() }
      setMode('listening')
    } catch {
      setTyping(true)
      setMode('listening')
      toast("Microphone isn't available - you can type instead.", { error: true })
    }
  }

  const send = async ({ audio, words }) => {
    setMode('thinking')
    const form = new FormData()
    if (audio) form.append('file', audio, 'turn.webm')
    if (words) form.append('text', words)
    try {
      const result = await api(`/calls/${call.id}/assistant/turn`, { method: 'POST', form })
      await say(result)
    } catch (e) {
      if (e.code === 'call_over') { setMode('ended'); onEnd(); return }
      toast(e.message, { error: true })
      listen()
    }
  }

  const finishTurn = async () => {
    const r = await rec.stop()
    if (!r) return
    if (!vad.current.heard || r.seconds < 0.8) { listen(); return }
    send({ audio: r.blob })
  }

  // Voice activity: stop listening after ~1.3s of silence following speech.
  useEffect(() => {
    if (!rec.recording || mode !== 'listening') return
    const now = Date.now()
    if (rec.level > 0.12) { vad.current.lastLoud = now; if (now - vad.current.startedAt > 300) vad.current.heard = true }
    if (vad.current.heard && now - vad.current.lastLoud > 1300) finishTurn()
  }, [rec.level]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (started.current === call.id) return // start the conversation once per call
    started.current = call.id
    api(`/calls/${call.id}/assistant/start`, { method: 'POST' }).then(say).catch((e) => { toast(e.message, { error: true }); onEnd() })
  }, [call.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const label = { starting: 'Connecting…', speaking: 'Speaking…', listening: rec.recording ? 'Listening… just talk' : 'Your turn', thinking: 'Thinking…', ended: 'Call ended' }[mode]
  const bars = Array.from({ length: 9 }, (_, i) => 6 + Math.round((mode === 'listening' ? rec.level : mode === 'speaking' ? 0.5 : 0.05) * 22 * (0.6 + Math.abs(Math.sin(i * 1.7 + elapsed)) * 0.4)))

  return (
    <div className="call-overlay" role="dialog" aria-label="Call with assistant">
      <Avatar name={call.assistant_name} size="xl" />
      <div>
        <div className="who">{call.assistant_name}</div>
        <div className="state mt-4">{call.direction === 'assistant_outbound' ? 'Calling on behalf of' : 'Answering for'} {call.other?.name} · {duration(elapsed)}</div>
      </div>
      <div className="level" aria-hidden="true">{bars.map((h, i) => <span key={i} style={{ height: h }} />)}</div>
      <div className="state">{label}</div>
      <div className="call-transcript" ref={scroller}>
        {lines.map((l, i) => <div key={i} className={`line ${l.who === 'me' ? 'me' : ''}`}>{l.text}</div>)}
      </div>
      {typing && mode === 'listening' && (
        <form className="row" style={{ width: 'min(560px, 100%)' }} onSubmit={(e) => { e.preventDefault(); if (text.trim()) { send({ words: text.trim() }); setText('') } }}>
          <input className="input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Type what you want to say" autoFocus
            style={{ background: 'transparent', color: 'inherit', borderColor: 'currentColor' }} />
          <button className="call-btn" style={{ width: 40, height: 40 }} aria-label="Send"><Send size={18} /></button>
        </form>
      )}
      <div className="call-actions">
        {mode === 'listening' && rec.recording && (
          <div><button className="call-btn on" onClick={finishTurn} aria-label="Done speaking"><Mic /></button><div className="call-label">Done</div></div>
        )}
        <div><button className="call-btn" onClick={() => { const t = !typing; setTyping(t); if (t) rec.cancel(); else listen() }} aria-label="Type instead"><Keyboard /></button><div className="call-label">{typing ? 'Speak' : 'Type'}</div></div>
        <div><button className="call-btn solid" onClick={() => { alive.current = false; rec.cancel(); onEnd() }} aria-label="End call"><PhoneOff /></button><div className="call-label">End</div></div>
      </div>
    </div>
  )
}
