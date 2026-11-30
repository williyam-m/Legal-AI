import { useEffect, useState } from 'react'
import { Mic, Square, Volume2, VolumeX } from 'lucide-react'
import { speak, stopSpeaking, transcribe, useRecorder, voiceSupported } from '../lib/voice'
import { useToast } from './ui'

/** Mic button: records, transcribes and hands the text to `onText`. */
export function DictateButton({ onText, language, size = 'btn-sm', label = 'Speak' }) {
  const toast = useToast()
  const { recording, seconds, start, stop } = useRecorder({ maxSeconds: 90 })
  const [busy, setBusy] = useState(false)
  if (!voiceSupported()) return null
  const toggle = async () => {
    if (busy) return
    if (!recording) {
      try { await start() } catch { toast("Couldn't use the microphone. Check your browser permissions.", { error: true }) }
      return
    }
    const result = await stop()
    if (!result || result.seconds < 0.6) return
    setBusy(true)
    try {
      const { text } = await transcribe(result.blob, language)
      if (text) onText(text)
      else toast("Didn't catch that. Please try again.", { error: true })
    } catch (e) {
      toast(e.message, { error: true })
    } finally { setBusy(false) }
  }
  return (
    <button type="button" className={`btn btn-ghost btn-icon ${size}`} onClick={toggle}
      title={recording ? 'Stop and use what I said' : label} aria-label={recording ? 'Stop recording' : label}
      style={recording ? { background: 'var(--fg)', color: 'var(--bg)', width: 'auto', padding: '0 10px' } : undefined}>
      {busy ? <span className="spinner" /> : recording ? <><Square size={14} /><span className="small">{seconds}s</span></> : <Mic />}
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
