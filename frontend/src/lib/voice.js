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

/** Record from the microphone. stop() resolves with { blob, seconds }. */
export function useRecorder({ maxSeconds = 120 } = {}) {
  const [recording, setRecording] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [level, setLevel] = useState(0)
  const rec = useRef(null)

  const cleanup = useCallback(() => {
    const r = rec.current
    if (!r) return
    clearInterval(r.timer)
    cancelAnimationFrame(r.raf)
    r.stream.getTracks().forEach((t) => t.stop())
    r.ctx?.close().catch(() => {})
    rec.current = null
    setRecording(false)
    setLevel(0)
  }, [])

  useEffect(() => cleanup, [cleanup])

  const start = useCallback(async () => {
    if (rec.current) return
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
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
      const s = Math.round((Date.now() - started) / 1000)
      setSeconds(s)
      if (s >= maxSeconds) rec.current?.recorder.state === 'recording' && rec.current.recorder.stop()
    }, 250)
    rec.current = { stream, recorder, chunks, started, timer, ctx, raf, mime: recorder.mimeType || mime || 'audio/webm' }
    recorder.start(250)
    setSeconds(0)
    setRecording(true)
  }, [maxSeconds])

  const stop = useCallback(() => new Promise((resolve) => {
    const r = rec.current
    if (!r) { resolve(null); return }
    const finish = () => {
      const blob = new Blob(r.chunks, { type: r.mime.split(';')[0] })
      const secs = (Date.now() - r.started) / 1000
      cleanup()
      resolve({ blob, seconds: secs, mime: r.mime })
    }
    if (r.recorder.state === 'inactive') finish()
    else { r.recorder.onstop = finish; r.recorder.stop() }
  }), [cleanup])

  const cancel = useCallback(() => { const r = rec.current; if (r) { r.recorder.onstop = null; try { r.recorder.stop() } catch { /* */ } cleanup() } }, [cleanup])

  return { recording, seconds, level, start, stop, cancel }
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

/** Play base64 WAV returned by the call assistant. Resolves when finished. */
export function playBase64(b64) {
  return new Promise((resolve) => {
    if (!b64) { resolve(); return }
    stopSpeaking()
    const audio = new Audio(`data:audio/wav;base64,${b64}`)
    current = audio
    audio.onended = () => { current = null; resolve() }
    audio.onerror = () => { current = null; resolve() }
    audio.play().catch(() => resolve())
  })
}
