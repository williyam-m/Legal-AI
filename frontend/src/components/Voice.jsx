import { useEffect, useId, useRef, useState } from 'react'
import { Mic, Square, Volume2, VolumeX } from 'lucide-react'
import { SPEECH_EVENT, speak, speakingOwner, stopSpeaking, transcribe, useRecorder, voiceSupported } from '../lib/voice'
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

/** Speaker button: press to read aloud, press again (or Escape) to stop. */
export function ListenButton({ text, language, size = 'btn-sm' }) {
  const id = useId()
  const [playing, setPlaying] = useState(() => speakingOwner() === id)
  useEffect(() => {
    const onChange = (e) => setPlaying(e.detail?.owner === id)
    window.addEventListener(SPEECH_EVENT, onChange)
    return () => {
      window.removeEventListener(SPEECH_EVENT, onChange)
      if (speakingOwner() === id) stopSpeaking() // don't keep talking after the text is gone
    }
  }, [id])
  useEffect(() => {
    if (!playing) return undefined
    const onKey = (e) => { if (e.key === 'Escape' && speakingOwner() === id) stopSpeaking() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [playing, id])
  if (!text) return null
  return (
    <button type="button" className={`btn btn-ghost btn-icon ${size}`} aria-label={playing ? 'Stop reading' : 'Read aloud'}
      title={playing ? 'Stop' : 'Read aloud'} aria-pressed={playing}
      onClick={() => { if (speakingOwner() === id) stopSpeaking(); else speak(text, language, id) }}>
      {playing ? <VolumeX /> : <Volume2 />}
    </button>
  )
}
