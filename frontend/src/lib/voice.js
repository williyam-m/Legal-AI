// Microphone recording, speech-to-text and read-aloud helpers.
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

export function pickMime() {
  if (typeof MediaRecorder === 'undefined') return null
  for (const m of ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']) {
    if (MediaRecorder.isTypeSupported(m)) return m
  }
  return ''
}

export const voiceSupported = () => typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined'

/**
 * Record from the microphone. stop() resolves with { blob, seconds, mime } (or null).
 * `starting` is true while the browser opens the microphone (permission prompt); a stop/cancel
 * during that time is honoured as soon as the microphone opens, so a stream is never left running.
 */
export function useRecorder({ maxSeconds = 120 } = {}) {
  const [recording, setRecording] = useState(false)
  const [starting, setStarting] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [level, setLevel] = useState(0)
  const rec = useRef(null)
  const opening = useRef(null) // { promise, abort } while getUserMedia is pending
  const mounted = useRef(true)

  const cleanup = useCallback(() => {
    const r = rec.current
    if (!r) return
    clearInterval(r.timer)
    cancelAnimationFrame(r.raf)
    r.stream.getTracks().forEach((t) => t.stop())
    r.ctx?.close().catch(() => {})
    rec.current = null
    if (mounted.current) { setRecording(false); setLevel(0) }
  }, [])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      if (opening.current) opening.current.abort = true
      const r = rec.current
      if (r) { r.recorder.onstop = null; try { r.recorder.stop() } catch { /* already stopped */ } }
      cleanup()
    }
  }, [cleanup])

  const start = useCallback(async () => {
    if (rec.current) return
    if (opening.current) { await opening.current.promise.catch(() => {}); return } // already opening: never open a second stream
    const pending = { abort: false }
    pending.promise = navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
    opening.current = pending
    setStarting(true)
    let stream
    try {
      stream = await pending.promise
    } finally {
      opening.current = null
      if (mounted.current) setStarting(false)
    }
    if (pending.abort || !mounted.current || rec.current) { // stopped (or unmounted) while the mic was opening
      stream.getTracks().forEach((t) => t.stop())
      return
    }
    const mime = pickMime()
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
    const chunks = []
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data) }
    const started = Date.now()
    let ctx, raf
    try {
      ctx = new AudioContext()
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 256
      ctx.createMediaStreamSource(stream).connect(analyser)
      const buf = new Uint8Array(analyser.frequencyBinCount)
      const tick = () => {
        analyser.getByteTimeDomainData(buf)
        let peak = 0
        for (let i = 0; i < buf.length; i++) peak = Math.max(peak, Math.abs(buf[i] - 128))
        setLevel(Math.min(1, peak / 64))
        raf = requestAnimationFrame(tick)
        if (rec.current) rec.current.raf = raf
      }
      tick()
    } catch { /* level meter is optional */ }
    const timer = setInterval(() => {
      const s = Math.min(maxSeconds, Math.round((Date.now() - started) / 1000))
      setSeconds(s)
      if (s >= maxSeconds && rec.current?.recorder.state === 'recording') { clearInterval(timer); rec.current.recorder.stop() }
    }, 250)
    rec.current = { stream, recorder, chunks, started, timer, ctx, raf, mime: recorder.mimeType || mime || 'audio/webm' }
    recorder.start(250)
    setSeconds(0)
    setRecording(true)
  }, [maxSeconds])

  const stop = useCallback(() => new Promise((resolve) => {
    if (opening.current) { opening.current.abort = true; resolve(null); return }
    const r = rec.current
    if (!r) { resolve(null); return }
    if (r.stopping) { r.stopping.push(resolve); return } // pressed again while finishing
    r.stopping = [resolve]
    let done = false
    const finish = () => {
      if (done) return
      done = true
      clearTimeout(guard)
      const blob = new Blob(r.chunks, { type: r.mime.split(';')[0] })
      const secs = (Date.now() - r.started) / 1000
      if (rec.current === r) cleanup()
      const result = { blob, seconds: secs, mime: r.mime }
      for (const fn of r.stopping) fn(result)
    }
    // Some browsers never fire "stop" (device unplugged, track ended): don't leave the mic on.
    const guard = setTimeout(finish, 1500)
    r.recorder.onstop = finish
    if (r.recorder.state === 'inactive') finish()
    else { try { r.recorder.stop() } catch { finish() } }
  }), [cleanup])

  const cancel = useCallback(() => {
    if (opening.current) opening.current.abort = true
    const r = rec.current
    if (r) { r.recorder.onstop = null; try { r.recorder.stop() } catch { /* already stopped */ } cleanup() }
  }, [cleanup])

  return { recording, starting, seconds, level, start, stop, cancel }
}

export function extFor(mime) {
  if (mime.includes('ogg')) return 'ogg'
  if (mime.includes('mp4')) return 'm4a'
  return 'webm'
}

/** Send audio to the server for transcription. */
export async function transcribe(blob, language) {
  const form = new FormData()
  form.append('file', blob, `speech.${extFor(blob.type || 'audio/webm')}`)
  if (language) form.append('language', language)
  return api('/voice/transcribe', { method: 'POST', form })
}

/* ---------------------------------------------------------------- read aloud */
let current = null
export function stopSpeaking() {
  if (current) { current.pause(); current.src = ''; current = null }
  window.dispatchEvent(new Event('legalai:speech-stop'))
}

/** Speak text with the server voice (Indian languages); falls back to the browser voice. */
export async function speak(text, language) {
  stopSpeaking()
  try {
    const res = await api('/voice/speak', { method: 'POST', body: { text, language }, raw: true })
    const url = URL.createObjectURL(await res.blob())
    const audio = new Audio(url)
    current = audio
    await new Promise((resolve) => {
      audio.onended = resolve
      audio.onerror = resolve
      audio.onpause = resolve
      audio.play().catch(resolve)
    })
    URL.revokeObjectURL(url)
  } catch {
    if ('speechSynthesis' in window) {
      await new Promise((resolve) => {
        const u = new SpeechSynthesisUtterance(text)
        u.lang = language === 'ta' ? 'ta-IN' : language === 'hi' ? 'hi-IN' : 'en-IN'
        u.onend = resolve
        u.onerror = resolve
        window.speechSynthesis.speak(u)
      })
    }
  } finally {
    current = null
  }
}

/** Play base64 WAV returned by the call assistant. Resolves when finished; onProgress(0..1) follows playback. */
export function playBase64(b64, onProgress) {
  return new Promise((resolve) => {
    if (!b64) { resolve(); return }
    stopSpeaking()
    const audio = new Audio(`data:audio/wav;base64,${b64}`)
    if (onProgress) audio.ontimeupdate = () => { if (audio.duration > 0) onProgress(Math.min(1, audio.currentTime / audio.duration)) }
    current = audio
    audio.onended = () => { current = null; resolve() }
    audio.onerror = () => { current = null; resolve() }
    audio.play().catch(() => resolve())
  })
}
