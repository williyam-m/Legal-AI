import { useEffect, useRef, useState } from 'react'
import { Mic, Square, Volume2, VolumeX } from 'lucide-react'
import { speak, stopSpeaking, transcribe, useRecorder, voiceSupported } from '../lib/voice'
import { useToast } from './ui'

/**
 * Mic button: press to talk, press again to stop and use what was said.
 * Every state can be stopped from the same button: opening the mic (cancels), recording (stops and
 * transcribes) and transcribing (cancels; the result is discarded). Escape stops too.
 */
export function DictateButton({ onText, language, size = 'btn-sm', label = 'Speak' }) {
  const toast = useToast()
  const { recording, starting, seconds, start, stop, cancel } = useRecorder({ maxSeconds: 90 })
  const [busy, setBusy] = useState(false)
  const job = useRef(0)       // bumps to discard an in-flight transcription
  const onTextRef = useRef(onText)
  onTextRef.current = onText

  const finish = async () => {
    const result = await stop()
    if (!result || result.seconds < 0.6 || !result.blob.size) return
    const mine = ++job.current
    setBusy(true)
    try {
      const { text } = await transcribe(result.blob, language)
      if (mine !== job.current) return
      if (text) onTextRef.current(text)
      else toast("Didn't catch that. Please try again.", { error: true })
    } catch (e) {
      if (mine === job.current) toast(e.message, { error: true })
    } finally {
      if (mine === job.current) setBusy(false)
    }
  }

  const toggle = async () => {
    if (busy) { job.current += 1; setBusy(false); return } // stop waiting for the transcript
    if (starting) { cancel(); return }
    if (recording) { await finish(); return }
    try {
      await start()
    } catch {
      toast("Couldn't use the microphone. Check your browser permissions.", { error: true })
    }
  }

  // Escape stops a recording (and uses it) from anywhere on the page.
  useEffect(() => {
    if (!recording && !starting) return undefined
    const onKey = (e) => { if (e.key === 'Escape') { e.stopPropagation(); if (starting) cancel(); else finish() } }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }) // eslint-disable-line react-hooks/exhaustive-deps

  if (!voiceSupported()) return null
  const live = recording || starting
  const title = busy ? 'Cancel' : starting ? 'Cancel' : recording ? 'Stop and use what I said' : label
  return (
    <button type="button" className={`btn btn-ghost btn-icon ${size} ${live ? 'dictating' : ''}`} onClick={toggle}
      title={title} aria-label={busy ? 'Cancel transcription' : starting ? 'Cancel recording' : recording ? 'Stop recording' : label}
      aria-pressed={live}>
      {busy ? <span className="spinner" /> : live ? <><Square size={12} fill="currentColor" /><span className="small">{starting ? '…' : `${seconds}s`}</span></> : <Mic />}
    </button>
  )
}

/** Speaker button: reads text aloud. */
export function ListenButton({ text, language, size = 'btn-sm' }) {
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    const off = () => setPlaying(false)
    window.addEventListener('legalai:speech-stop', off)
    return () => window.removeEventListener('legalai:speech-stop', off)
  }, [])
  if (!text) return null
  return (
    <button type="button" className={`btn btn-ghost btn-icon ${size}`} aria-label={playing ? 'Stop reading' : 'Read aloud'}
      title={playing ? 'Stop' : 'Read aloud'}
      onClick={async () => {
        if (playing) { stopSpeaking(); setPlaying(false); return }
        setPlaying(true)
        await speak(text, language)
        setPlaying(false)
      }}>
      {playing ? <VolumeX /> : <Volume2 />}
    </button>
  )
}
