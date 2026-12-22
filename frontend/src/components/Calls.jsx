/* Calls: peer-to-peer voice and video with screen sharing (relay fallback), live transcripts saved to the
   case file, incoming-call alerts and assistant-handled calls. */
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Bot, Captions, Keyboard, Lock, Maximize2, Mic, MicOff, Minimize2, MonitorOff, MonitorUp, Phone, PhoneOff, PictureInPicture2,
  Send, Square, Video, VideoOff,
} from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { CallTranscriber, LiveVoiceSession, liveVoiceSupported } from '../lib/liveCall'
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
// One audio and one video transceiver are negotiated up front, so the camera and screen sharing can be
// switched on and off mid-call with replaceTrack() - no renegotiation, on voice and video calls alike.
class Peer {
  constructor({ callId, iceServers, caller, onRemote, onState, onMedia }) {
    this.callId = callId
    this.caller = caller
    this.pending = []
    this.onMedia = onMedia
    this.remote = new MediaStream()
    this.pc = new RTCPeerConnection({ iceServers })
    this.pc.onicecandidate = (e) => { if (e.candidate) this.signal({ type: 'ice', candidate: e.candidate.toJSON() }) }
    this.pc.ontrack = (e) => {
      if (!this.remote.getTracks().includes(e.track)) this.remote.addTrack(e.track)
      onRemote(this.remote)
    }
    this.pc.onconnectionstatechange = () => onState(this.pc.connectionState)
    this.audio = null
    this.video = null
  }
  signal(data) { rt.send({ type: 'call.signal', call_id: this.callId, data }) }
  // The caller creates the transceivers; the callee attaches its tracks to the ones in the offer.
  setLocal(audioTrack, videoTrack) {
    this.audioTrack = audioTrack
    this.videoTrack = videoTrack || null
    if (!this.caller) return
    this.audio = this.pc.addTransceiver(audioTrack || 'audio', { direction: 'sendrecv' })
    this.video = this.pc.addTransceiver(videoTrack || 'video', { direction: 'sendrecv' })
  }
  async attach() {
    for (const t of this.pc.getTransceivers()) {
      const kind = t.receiver.track?.kind
      if (kind === 'audio' && !this.audio) this.audio = t
      if (kind === 'video' && !this.video) this.video = t
    }
    if (this.audio) { this.audio.direction = 'sendrecv'; await this.audio.sender.replaceTrack(this.audioTrack || null) }
    if (this.video) { this.video.direction = 'sendrecv'; await this.video.sender.replaceTrack(this.videoTrack || null) }
  }
  async sendVideo(track) {
    this.videoTrack = track || null
    if (this.video) await this.video.sender.replaceTrack(this.videoTrack).catch(() => {})
  }
  async offer(opts) {
    const offer = await this.pc.createOffer(opts)
    await this.pc.setLocalDescription(offer)
    this.signal({ type: 'offer', sdp: offer.sdp })
  }
  async handle(data) {
    if (data.type === 'offer') {
      await this.pc.setRemoteDescription({ type: 'offer', sdp: data.sdp })
      await this.attach()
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
    } else if (data.type === 'media') {
      this.onMedia({ camera: !!data.camera, screen: !!data.screen })
    }
  }
  async flush() { for (const c of this.pending.splice(0)) await this.pc.addIceCandidate(c).catch(() => {}) }
  close() { try { this.pc.close() } catch { /* already closed */ } }
}

const CAMERA = { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' }
export const screenShareSupported = () => typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getDisplayMedia
// Document Picture-in-Picture (Chromium 116+) pops the whole call UI out; plain video PiP is the fallback.
const docPipSupported = () => typeof window !== 'undefined' && 'documentPictureInPicture' in window
const popOutSupported = () => docPipSupported() || (typeof document !== 'undefined' && !!document.pictureInPictureEnabled)

/** The page's styles and theme, copied into a Picture-in-Picture window. */
function copyStyles(win) {
  for (const node of document.head.querySelectorAll('style, link[rel="stylesheet"]')) {
    const copy = node.cloneNode(true)
    if (copy.tagName === 'LINK') copy.href = node.href // absolute, the PiP document has no base URL of its own
    win.document.head.appendChild(copy)
  }
  win.document.documentElement.setAttribute('data-theme', document.documentElement.getAttribute('data-theme') || 'light')
  win.document.title = document.title
  win.document.body.className = 'pip-body'
}

/** Drag an element with the mouse, touch or arrow keys; it stays inside the window. */
function useDraggable() {
  const [pos, setPos] = useState({ x: 0, y: 0 })
  const drag = useRef(null)
  const move = (el, dx, dy, from) => {
    const r = el.getBoundingClientRect()
    const win = el.ownerDocument.defaultView
    const x = Math.min(Math.max(dx, -r.left), win.innerWidth - r.right)
    const y = Math.min(Math.max(dy, -r.top), win.innerHeight - r.bottom)
    setPos({ x: from.x + x, y: from.y + y })
  }
  const bind = {
    onPointerDown: (e) => {
      if (e.button !== 0 || e.target.closest('button, input, a')) return
      drag.current = { id: e.pointerId, sx: e.clientX, sy: e.clientY, from: pos, el: e.currentTarget, base: e.currentTarget.getBoundingClientRect() }
      e.currentTarget.setPointerCapture(e.pointerId)
    },
    onPointerMove: (e) => {
      const d = drag.current
      if (!d || d.id !== e.pointerId) return
      const win = d.el.ownerDocument.defaultView
      const x = Math.min(Math.max(e.clientX - d.sx, -d.base.left), win.innerWidth - d.base.right)
      const y = Math.min(Math.max(e.clientY - d.sy, -d.base.top), win.innerHeight - d.base.bottom)
      setPos({ x: d.from.x + x, y: d.from.y + y })
    },
    onPointerUp: (e) => { if (drag.current?.id === e.pointerId) drag.current = null },
    onPointerCancel: (e) => { if (drag.current?.id === e.pointerId) drag.current = null },
    onKeyDown: (e) => {
      const step = e.shiftKey ? 60 : 20
      const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key]
      if (!d || e.target !== e.currentTarget) return
      e.preventDefault()
      move(e.currentTarget, d[0], d[1], pos)
    },
  }
  return { bind, style: { transform: `translate(${pos.x}px, ${pos.y}px)` } }
}

/** What the call screens show: status line, whose video, recording state. */
function callStatus(call, phase, elapsed, media) {
  const status = phase === 'calling' ? 'Ringing…' : phase === 'connecting' ? 'Connecting…' : phase === 'ended' ? 'Call ended' : duration(elapsed)
  const remoteVideo = phase === 'live' && (media.remoteMedia.camera || media.remoteMedia.screen) && media.remoteStream
  return { status, remoteVideo, recording: media.transcript === 'on' }
}

export function CallProvider({ children }) {
  const toast = useToast()
  const [call, setCall] = useState(null)          // active or outgoing call
  const [incoming, setIncoming] = useState(null)  // ringing call for me
  const [phase, setPhase] = useState('idle')      // idle | calling | connecting | live | assistant | ended
  const [muted, setMuted] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [camera, setCamera] = useState(false)     // my camera is being sent
  const [sharing, setSharing] = useState(false)   // my screen is being sent
  const [remoteMedia, setRemoteMedia] = useState({ camera: false, screen: false })
  const [localStream, setLocalStream] = useState(null)
  const [remoteStream, setRemoteStream] = useState(null)
  const [captions, setCaptions] = useState([])    // live transcript lines (both sides)
  const [transcript, setTranscript] = useState('idle') // idle | on | off | unavailable
  const [view, setView] = useState('full')        // full | mini | pip (people calls only)
  const [pipWin, setPipWin] = useState(null)      // Document Picture-in-Picture window
  const pipRef = useRef(null)
  const peer = useRef(null)
  const local = useRef(null)      // microphone (+ camera) stream
  const screen = useRef(null)     // screen-share stream
  const transcriber = useRef(null)
  const remoteAudio = useRef(null)
  const startedAt = useRef(null)
  const callRef = useRef(null)
  const mediaRef = useRef({ camera: false, screen: false })
  callRef.current = call

  const sendMedia = (next) => {
    mediaRef.current = { ...mediaRef.current, ...next }
    peer.current?.signal({ type: 'media', ...mediaRef.current })
  }

  /* -------- minimise / pop out -------- */
  const closePip = () => {
    const w = pipRef.current
    pipRef.current = null
    setPipWin(null)
    setView('full')
    if (w && !w.closed) w.close()
  }

  const popOut = async () => {
    if (pipRef.current) { pipRef.current.focus(); return }
    if (docPipSupported()) {
      try {
        const w = await window.documentPictureInPicture.requestWindow({ width: 360, height: 320 })
        copyStyles(w)
        pipRef.current = w
        // Closing the pop-out (its own X or "Back to tab") brings the call back into the page.
        w.addEventListener('pagehide', () => { if (pipRef.current === w) { pipRef.current = null; setPipWin(null); setView('full') } })
        setPipWin(w)
        setView('pip')
        return
      } catch { /* fall back to video Picture-in-Picture */ }
    }
    const video = document.querySelector('video.from-peer')
    if (video && document.pictureInPictureEnabled) {
      video.requestPictureInPicture().catch(() => toast("Couldn't pop out the video.", { error: true }))
      return
    }
    setView('mini')
    toast("This browser can't pop calls out - the call is minimised instead.")
  }

  const backToTab = () => { closePip(); window.focus() }

  const cleanup = useCallback((message) => {
    transcriber.current?.close(); transcriber.current = null
    peer.current?.close(); peer.current = null; peerPromise.current = null
    local.current?.getTracks().forEach((t) => t.stop()); local.current = null
    screen.current?.getTracks().forEach((t) => t.stop()); screen.current = null
    if (remoteAudio.current) remoteAudio.current.srcObject = null
    stopSpeaking()
    startedAt.current = null
    mediaRef.current = { camera: false, screen: false }
    setMuted(false); setCamera(false); setSharing(false); setRemoteMedia({ camera: false, screen: false })
    setLocalStream(null); setRemoteStream(null); setTranscript('idle')
    closePip()
    setPhase((p) => (p === 'idle' ? 'idle' : 'ended'))
    setTimeout(() => { setCall(null); setPhase('idle'); setElapsed(0); setCaptions([]) }, message ? 1600 : 0)
    if (message) toast(message)
  }, [toast]) // eslint-disable-line react-hooks/exhaustive-deps

  // The assistant's call screen is always full size.
  useEffect(() => { if (phase === 'assistant') closePip() }, [phase]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (phase !== 'live' && phase !== 'assistant') return undefined
    startedAt.current = startedAt.current || Date.now()
    const t = setInterval(() => setElapsed(Math.round((Date.now() - startedAt.current) / 1000)), 500)
    return () => clearInterval(t)
  }, [phase])

  // Live transcript: once connected, stream my own microphone to the transcriber.
  useEffect(() => {
    if (phase !== 'live' || !call?.transcribe || transcriber.current || !local.current) return
    const t = new CallTranscriber({ callId: call.id, stream: local.current, onState: setTranscript })
    transcriber.current = t
    t.setMuted(muted)
    t.start()
  }, [phase, call?.id, call?.transcribe]) // eslint-disable-line react-hooks/exhaustive-deps

  // Concurrent callers (ringing + answered) share one request, so the camera and mic are opened once.
  const mediaPromise = useRef(null)
  const getMedia = (video) => {
    if (local.current) return Promise.resolve(local.current)
    if (!mediaPromise.current) mediaPromise.current = openMedia(video).finally(() => { mediaPromise.current = null })
    return mediaPromise.current
  }
  const openMedia = async (video) => {
    const audio = { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    let stream
    if (video) {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio, video: CAMERA })
      } catch {
        toast("Couldn't use the camera - continuing with voice.", { error: true })
      }
    }
    if (!stream) stream = await navigator.mediaDevices.getUserMedia({ audio })
    local.current = stream
    setLocalStream(stream)
    setCamera(stream.getVideoTracks().length > 0)
    mediaRef.current.camera = stream.getVideoTracks().length > 0
    return stream
  }

  const peerPromise = useRef(null)
  const ensurePeer = (c) => {
    if (!peerPromise.current) peerPromise.current = makePeer(c).catch((e) => { peerPromise.current = null; throw e })
    return peerPromise.current
  }

  const makePeer = async (c) => {
    const { ice_servers: iceServers } = await api('/calls/ice')
    const p = new Peer({
      callId: c.id, iceServers, caller: !c.incoming,
      onRemote: (stream) => {
        setRemoteStream(stream)
        if (remoteAudio.current && remoteAudio.current.srcObject !== stream) { remoteAudio.current.srcObject = stream; remoteAudio.current.play().catch(() => {}) }
      },
      onState: (state) => {
        if (state === 'connected') { clearTimeout(p.restartTimer); setPhase('live'); p.signal({ type: 'media', ...mediaRef.current }) }
        if (state === 'failed') {
          // Try once to find a new network path (ICE restart) before giving up on the call.
          if (!p.restarted) {
            p.restarted = true
            if (p.caller) p.offer({ iceRestart: true }).catch(() => {})
            p.restartTimer = setTimeout(() => { if (peer.current === p && p.pc.connectionState !== 'connected') { toast('The connection dropped.', { error: true }); hangup() } }, 10000) // eslint-disable-line no-use-before-define
            return
          }
          toast('The connection dropped.', { error: true }); hangup() // eslint-disable-line no-use-before-define
        }
      },
      onMedia: setRemoteMedia,
    })
    const stream = await getMedia(c.media === 'video')
    const cam = stream.getVideoTracks()[0]
    p.setLocal(stream.getAudioTracks()[0], screen.current?.getVideoTracks()[0] || cam)
    peer.current = p
    return p
  }

  const start = async (conversationId, { video = false } = {}) => {
    if (callRef.current) { toast("You're already on a call."); return }
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Calls need microphone access, which this browser does not allow.')
      const c = await api('/calls', { method: 'POST', body: { conversation_id: conversationId, media: video ? 'video' : 'audio' } })
      setCall(c)
      if (c.handled_by === 'assistant' && c.status === 'active') setPhase('assistant')
      else { setPhase('calling'); getMedia(c.media === 'video').catch(() => {}) }
    } catch (e) {
      toast(e.message, { error: true })
    }
  }

  const accept = async ({ video } = {}) => {
    const c = incoming
    setIncoming(null)
    try {
      const updated = await api(`/calls/${c.id}/accept`, { method: 'POST' })
      setCall(updated)
      if (updated.handled_by === 'assistant') { setPhase('assistant'); return }
      setPhase('connecting')
      await getMedia(video ?? updated.media === 'video')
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
    await api(`/calls/${c.id}/end`, { method: 'POST', body: {}, keepalive: true }).catch(() => {})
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
    transcriber.current?.setMuted(next)
    setMuted(next)
  }

  const toggleCamera = async () => {
    const stream = local.current
    if (!stream) return
    let track = stream.getVideoTracks()[0]
    if (camera) {
      track?.stop()
      if (track) stream.removeTrack(track)
      setCamera(false)
      if (!sharing) await peer.current?.sendVideo(null)
      sendMedia({ camera: false })
    } else {
      try {
        const cam = await navigator.mediaDevices.getUserMedia({ video: CAMERA })
        track = cam.getVideoTracks()[0]
        stream.addTrack(track)
      } catch {
        toast("Couldn't use the camera.", { error: true })
        return
      }
      setCamera(true)
      if (!sharing) await peer.current?.sendVideo(track)
      sendMedia({ camera: true })
    }
    setLocalStream(new MediaStream(stream.getTracks()))
  }

  const stopShare = useCallback(async () => {
    screen.current?.getTracks().forEach((t) => t.stop())
    screen.current = null
    setSharing(false)
    await peer.current?.sendVideo(local.current?.getVideoTracks()[0] || null)
    sendMedia({ screen: false })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const toggleShare = async () => {
    if (sharing) { await stopShare(); return }
    let display
    try {
      display = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: { ideal: 15, max: 30 } }, audio: false })
    } catch {
      return // the person cancelled the picker
    }
    const track = display.getVideoTracks()[0]
    if (!track) return
    track.contentHint = 'detail'
    track.onended = () => { if (screen.current === display) stopShare() } // "Stop sharing" in the browser bar
    screen.current = display
    setSharing(true)
    await peer.current?.sendVideo(track)
    sendMedia({ screen: true })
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
    local.current?.getVideoTracks().forEach((t) => { t.stop(); local.current.removeTrack(t) })
    setCamera(false)
    setPhase('assistant')
  })
  useEvent('call.ended', (c) => {
    if (incoming?.id === c.id) setIncoming(null)
    if (callRef.current?.id === c.id && phase !== 'assistant') {
      const msg = c.status === 'declined' ? 'Call declined' : c.status === 'missed' || c.status === 'no_answer' ? 'No answer' : 'Call ended'
      cleanup(msg)
    } else if (callRef.current?.id === c.id) {
      // The assistant may still be saying goodbye; the call screen hangs up when it finishes.
      const id = c.id
      setTimeout(() => { if (callRef.current?.id === id) cleanup('Call ended') }, 12000)
    }
  })
  useEvent('call.signal', async ({ call_id: id, data }) => {
    if (callRef.current?.id !== id) return
    try {
      const p = await ensurePeer(callRef.current)
      await p.handle(data)
    } catch (e) { console.error(e) }
  })
  useEvent('call.caption', (line) => {
    if (callRef.current?.id !== line.call_id) return
    setCaptions((xs) => [...xs, line].slice(-40))
  })

  // Closing or reloading the tab mid-call hangs up, so neither side is left "on a call".
  useEffect(() => {
    const onHide = (e) => {
      const c = callRef.current
      if (c && !e.persisted) api(`/calls/${c.id}/end`, { method: 'POST', body: {}, keepalive: true }).catch(() => {})
    }
    window.addEventListener('pagehide', onHide)
    return () => window.removeEventListener('pagehide', onHide)
  }, [])

  useRingtone(!!incoming, 'ring')
  useRingtone(phase === 'calling', 'back')

  const value = { start, call, phase }
  const media = { camera, sharing, remoteMedia, localStream, remoteStream, screenStream: sharing ? screen.current : null, captions, transcript }
  return (
    <CallContext.Provider value={value}>
      {children}
      <audio ref={remoteAudio} autoPlay playsInline />
      {incoming && !call && <IncomingCall call={incoming} onAccept={accept} onDecline={decline} />}
      {call && phase !== 'idle' && (
        phase === 'assistant'
          ? <AssistantCall call={call} elapsed={elapsed} onEnd={hangup} />
          : view === 'mini'
            ? <CallMini call={call} phase={phase} elapsed={elapsed} muted={muted} media={media}
                onMute={toggleMute} onEnd={hangup} onExpand={() => setView('full')} onPopOut={popOut} />
            : view === 'pip' && pipWin
              ? <>
                  {createPortal(
                    <CallMini pip call={call} phase={phase} elapsed={elapsed} muted={muted} media={media}
                      onMute={toggleMute} onEnd={hangup} onExpand={backToTab} />,
                    pipWin.document.body,
                  )}
                  <CallPill call={call} phase={phase} elapsed={elapsed} media={media} onReturn={backToTab} />
                </>
              : <CallScreen call={call} phase={phase} elapsed={elapsed} muted={muted} media={media}
                  onMute={toggleMute} onCamera={toggleCamera} onShare={toggleShare} onEnd={hangup} onAssistant={toAssistant}
                  onMinimize={() => setView('mini')} onPopOut={popOut} />
      )}
    </CallContext.Provider>
  )
}

function IncomingCall({ call, onAccept, onDecline }) {
  const assistant = call.direction === 'assistant_outbound'
  const video = call.media === 'video'
  return (
    <div className="incoming-card" role="alertdialog" aria-label="Incoming call">
      <div className="row gap-12">
        <span className="pulse-ring"><Avatar name={assistant ? call.assistant_name : call.other?.name} initials={assistant ? undefined : call.other?.initials} size="lg" /></span>
        <div className="grow">
          <div className="tiny" style={{ opacity: 0.7 }}>{assistant ? 'Reminder call' : video ? 'Incoming video call' : 'Incoming call'}</div>
          <b style={{ fontSize: 16 }}>{assistant ? `${call.assistant_name}` : call.other?.name}</b>
          {assistant && <div className="tiny" style={{ opacity: 0.7 }}>on behalf of {call.other?.name}</div>}
        </div>
      </div>
      <div className="row mt-16 gap-12">
        <button className="btn btn-block" style={{ background: 'transparent', color: 'inherit', borderColor: 'currentColor' }} onClick={onDecline}><PhoneOff />Decline</button>
        {video && <button className="btn btn-block" style={{ background: 'transparent', color: 'inherit', borderColor: 'currentColor' }} onClick={() => onAccept({ video: false })}><Phone />Voice</button>}
        <button className="btn btn-block" style={{ background: 'var(--invert-fg)', color: 'var(--invert-bg)', borderColor: 'var(--invert-fg)' }} onClick={() => onAccept({ video })}>{video ? <Video /> : <Phone />}Answer</button>
      </div>
    </div>
  )
}

/** A <video> bound to a MediaStream. */
function StreamVideo({ stream, muted = true, className, mirror = false }) {
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (el.srcObject !== stream) el.srcObject = stream || null
    if (stream) el.play().catch(() => {})
  }, [stream, stream?.getTracks().length]) // eslint-disable-line react-hooks/exhaustive-deps
  return <video ref={ref} className={`${className || ''} ${mirror ? 'mirror' : ''}`} autoPlay playsInline muted={muted} />
}

/** Live transcript lines, newest last. Docked just above the call controls; drag it anywhere on screen. */
function CallCaptions({ lines, me, count = 2 }) {
  const { bind, style } = useDraggable()
  const recent = lines.slice(-count)
  return (
    <div className="call-cc-dock">
      <div className={`call-cc ${recent.length ? '' : 'empty'}`} style={style} {...bind} tabIndex={0} role="log" aria-live="polite"
        aria-label="Live transcript - drag, or use the arrow keys, to move it" title="Drag to move">
        {recent.map((l, i) => (
          <div key={`${l.at}-${i}`} className="call-cc-line"><b>{l.speaker_id === me ? 'You' : l.name}</b><span>{captionTail(l.text, 140)}</span></div>
        ))}
      </div>
    </div>
  )
}

/** Small floating call window (minimised in the page, or inside Picture-in-Picture). */
function CallMini({ call, phase, elapsed, muted, media, onMute, onEnd, onExpand, onPopOut, pip = false }) {
  const { user } = useAuth()
  const { bind, style } = useDraggable()
  const { status, remoteVideo, recording } = callStatus(call, phase, elapsed, media)
  const last = media.captions.at(-1)
  return (
    <div className={`call-mini ${pip ? 'pip' : ''} ${remoteVideo ? 'has-video' : ''}`} role="dialog" aria-label="Call (minimised)"
      style={pip ? undefined : style} {...(pip ? {} : bind)}>
      {remoteVideo
        ? <StreamVideo stream={media.remoteStream} className={`call-mini-video from-peer ${media.remoteMedia.screen ? 'screen' : ''}`} />
        : <div className="call-mini-avatar"><Avatar name={call.other?.name} initials={call.other?.initials} size="lg" /></div>}
      <div className="call-mini-bar">
        <div className="grow" style={{ minWidth: 0 }}>
          <div className="call-mini-who">{call.other?.name}</div>
          <div className="call-mini-state">{status}{recording && <> · <span className="rec-dot" /> Transcribing</>}</div>
        </div>
      </div>
      {last && phase === 'live' && (
        <div className="call-mini-cc" aria-live="polite"><b>{last.speaker_id === user?.id ? 'You' : last.name}</b> {captionTail(last.text, 90)}</div>
      )}
      <div className="call-mini-actions">
        {phase !== 'calling' && (
          <button className={`call-btn sm ${muted ? 'on' : ''}`} onClick={onMute} aria-label={muted ? 'Unmute' : 'Mute'}>{muted ? <MicOff /> : <Mic />}</button>
        )}
        {onPopOut && popOutSupported() && (
          <button className="call-btn sm" onClick={onPopOut} aria-label="Pop out"><PictureInPicture2 /></button>
        )}
        <button className="call-btn sm" onClick={onExpand} aria-label={pip ? 'Back to tab' : 'Expand call'}><Maximize2 /></button>
        <button className="call-btn sm solid" onClick={onEnd} aria-label="End call"><PhoneOff /></button>
      </div>
    </div>
  )
}

/** While the call is popped out, a pill in the page shows it is still running. */
function CallPill({ call, phase, elapsed, media, onReturn }) {
  const { status, recording } = callStatus(call, phase, elapsed, media)
  return (
    <button className="call-pill" onClick={onReturn} aria-label="Return to call">
      <span className="rec-dot" />
      <span><b>{call.other?.name}</b> · {status}{recording ? ' · Transcribing' : ''}</span>
      <span className="call-pill-go">Picture-in-picture · return</span>
    </button>
  )
}

function CallScreen({ call, phase, elapsed, muted, media, onMute, onCamera, onShare, onEnd, onAssistant, onMinimize, onPopOut }) {
  const { user } = useAuth()
  const [cc, setCc] = useState(true)
  const fallback = call.assistant_fallback && call.direction === 'client_to_lawyer' && !call.incoming
  const { status, remoteVideo, recording } = callStatus(call, phase, elapsed, media)
  const localVideo = media.sharing ? media.screenStream : media.camera ? media.localStream : null
  const video = remoteVideo || localVideo
  return (
    <div className={`call-overlay ${video ? 'video' : ''}`} role="dialog" aria-label={call.media === 'video' ? 'Video call' : 'Call'}>
      {remoteVideo && <StreamVideo stream={media.remoteStream} className={`call-remote from-peer ${media.remoteMedia.screen ? 'screen' : ''}`} />}
      {localVideo && <StreamVideo stream={localVideo} className={remoteVideo ? 'call-self' : 'call-remote'} mirror={!media.sharing} />}
      <div className="call-corner">
        {popOutSupported() && <button className="call-btn sm" onClick={onPopOut} aria-label="Pop out" title="Picture-in-picture"><PictureInPicture2 /></button>}
        <button className="call-btn sm" onClick={onMinimize} aria-label="Minimise call" title="Minimise"><Minimize2 /></button>
      </div>
      <div className="call-top">
        {!remoteVideo && <span className={phase === 'calling' ? 'pulse-ring' : ''}><Avatar name={call.other?.name} initials={call.other?.initials} size="xl" /></span>}
        <div>
          <div className="who">{call.other?.name}</div>
          <div className="state mt-4">
            {status}
            {media.remoteMedia.screen && phase === 'live' && ' · sharing their screen'}
            {media.sharing && ' · you are sharing your screen'}
          </div>
          {(recording || phase === 'live') && (
            <div className="call-badges mt-8">
              {recording && <span className="call-rec"><span className="rec-dot" />Transcribing</span>}
              {phase === 'live' && <span className="call-rec" title="Media is encrypted in transit (DTLS-SRTP); transcripts are encrypted when stored"><Lock size={12} />Encrypted</span>}
            </div>
          )}
        </div>
      </div>
      {phase === 'calling' && fallback && (
        <p className="state" style={{ maxWidth: 360 }}>If they don't pick up in {call.ring_seconds}s, {call.assistant_name} will take your call.</p>
      )}
      <div className="call-bottom">
      {cc && phase === 'live' && call.transcribe && <CallCaptions lines={media.captions} me={user?.id} />}
      <div className="call-actions">
        {phase !== 'calling' && (
          <div><button className={`call-btn ${muted ? 'on' : ''}`} onClick={onMute} aria-label={muted ? 'Unmute' : 'Mute'}>{muted ? <MicOff /> : <Mic />}</button><div className="call-label">{muted ? 'Unmute' : 'Mute'}</div></div>
        )}
        {phase !== 'calling' && (
          <div><button className={`call-btn ${media.camera ? 'on' : ''}`} onClick={onCamera} aria-label={media.camera ? 'Turn camera off' : 'Turn camera on'}>{media.camera ? <Video /> : <VideoOff />}</button><div className="call-label">Camera</div></div>
        )}
        {phase === 'live' && screenShareSupported() && (
          <div><button className={`call-btn ${media.sharing ? 'on' : ''}`} onClick={onShare} aria-label={media.sharing ? 'Stop sharing' : 'Share screen'}>{media.sharing ? <MonitorOff /> : <MonitorUp />}</button><div className="call-label">{media.sharing ? 'Stop share' : 'Share'}</div></div>
        )}
        {phase === 'live' && call.transcribe && (
          <div><button className={`call-btn ${cc ? 'on' : ''}`} onClick={() => setCc((x) => !x)} aria-label={cc ? 'Hide captions' : 'Show captions'}><Captions /></button><div className="call-label">Captions</div></div>
        )}
        {phase === 'calling' && fallback && (
          <div><button className="call-btn" onClick={onAssistant} aria-label="Talk to the assistant"><Bot /></button><div className="call-label">Assistant</div></div>
        )}
        <div><button className="call-btn solid" onClick={onEnd} aria-label="End call"><PhoneOff /></button><div className="call-label">End</div></div>
      </div>
      </div>
    </div>
  )
}

/* -------- a call answered by the lawyer's assistant -------- */
function AssistantCall(props) {
  // Live, hands-free conversation where the browser supports it; recorded turns otherwise.
  const [live, setLive] = useState(liveVoiceSupported)
  return live
    ? <LiveAssistantCall {...props} onFallback={() => setLive(false)} />
    : <TurnAssistantCall {...props} />
}

/** The newest words of a line, so a caption always fits on one line and shows what is being said now. */
export function captionTail(text, max = 72) {
  const s = (text || '').replace(/\s+/g, ' ').trim()
  if (s.length <= max) return s
  const cut = s.slice(s.length - max)
  const space = cut.indexOf(' ')
  return `…${space > 0 && space < 20 ? cut.slice(space + 1) : cut}`
}

/** Words of `text` revealed so far for a playback position (0..1). */
function revealed(text, frac) {
  const words = (text || '').split(/\s+/).filter(Boolean)
  if (frac >= 1) return words.join(' ')
  return words.slice(0, Math.max(1, Math.ceil(words.length * frac))).join(' ')
}

/** One live caption line: the caller's words while they talk, then the reply as it's spoken. */
function CallCaption({ caption }) {
  if (!caption || (!caption.text && !caption.pending)) return <div className="call-caption" aria-hidden="true" />
  return (
    <div className={`call-caption ${caption.who}`} aria-live="polite">
      <span className="call-caption-text">
        {/* Right-aligned and clipped on the left, so the newest words are always visible. */}
        {caption.text && <span className="call-caption-words"><span>{captionTail(caption.text, 110)}</span></span>}
        {caption.pending && <span className="call-dots" aria-label="Working on a reply"><i /><i /><i /></span>}
      </span>
    </div>
  )
}

/* Live voice: the caller simply talks; a one-line caption follows what's being said and replies are spoken back. */
function LiveAssistantCall({ call, elapsed, onEnd, onFallback }) {
  const toast = useToast()
  const [caption, setCaption] = useState(null) // { who: 'me' | 'bot', text, pending }
  const [mode, setMode] = useState('starting')
  const [level, setLevel] = useState(0)
  const [muted, setMuted] = useState(false)
  const [typing, setTyping] = useState(false)
  const [text, setText] = useState('')
  const session = useRef(null)
  const modeRef = useRef(mode)
  modeRef.current = mode

  useEffect(() => {
    let endTimer
    let ending = false
    let gen = 0         // newest reply being spoken; older captions are ignored
    let utt = 0         // utterance currently shown
    let spoken = []     // words revealed so far, per sentence (index = seq) of the current reply
    const mine = (words, pending = false) => setCaption({ who: 'me', text: words, pending })
    const onEvent = (type, data) => {
      switch (type) {
        case 'open':
          gen = 0
          utt = 0
          spoken = []
          setMode('listening')
          break
        case 'mic-unavailable':
          setTyping(true)
          toast("Microphone isn't available - you can type instead.", { error: true })
          break
        case 'speech':
          if (data.on) {
            utt = data.utt || utt + 1
            setMode('hearing')
            mine('', false)
          } else if (modeRef.current === 'hearing') {
            setMode('transcribing')
            setCaption((c) => (c?.who === 'me' ? { ...c, pending: true } : c))
          }
          break
        case 'partial':
          if (data.utt === utt && data.text) mine(data.text, modeRef.current !== 'hearing')
          break
        case 'final':
          if (data.utt !== utt) break
          if (data.text) mine(data.text, true)
          else {
            setCaption((c) => (c?.who === 'me' ? null : c))
            if (modeRef.current === 'transcribing') setMode('listening')
          }
          break
        case 'status':
          if (data.state === 'listening' && modeRef.current === 'speaking') break // still playing the reply
          if (data.state === 'thinking') setCaption((c) => (c?.who === 'me' ? { ...c, pending: true } : { who: 'me', text: '', pending: true }))
          if (data.state === 'listening') setCaption((c) => (c?.who === 'me' && c.pending ? { ...c, pending: false } : c))
          setMode(data.state)
          break
        case 'reply':
          if (data.gen > gen) { gen = data.gen; spoken = [] }
          break
        case 'say': {
          if (data.gen < gen) break
          if (data.gen > gen) { gen = data.gen; spoken = [] }
          const words = revealed(data.text, data.frac)
          if (!words || spoken[data.seq] === words) break
          spoken[data.seq] = words
          setCaption({ who: 'bot', text: spoken.filter(Boolean).join(' ') })
          break
        }
        case 'interrupt':
          setCaption((c) => (c?.who === 'bot' ? null : c))
          break
        case 'playing':
          if (data.on) { if (!ending) setMode('speaking') } else if (ending) { clearTimeout(endTimer); endTimer = setTimeout(onEnd, 500) } else if (modeRef.current === 'speaking') setMode('listening')
          break
        case 'reconnecting': setMode('reconnecting'); break
        case 'error': if (data.message) toast(data.message, { error: true }); break
        case 'ended':
          // The goodbye is still playing: hang up once it finishes.
          ending = true
          setMode('ended')
          endTimer = setTimeout(onEnd, session.current?.playing ? 15000 : 1000)
          break
        case 'closed':
          if (ending) break
          if (!data.wasReady && ![4403, 4409, 4429].includes(data.code)) { onFallback(); break } // live voice not reachable
          if (data.code === 4429) toast('Too many calls right now. Please try again in a few minutes.', { error: true })
          setMode('ended')
          endTimer = setTimeout(onEnd, data.code === 4409 ? 0 : 1200)
          break
        default: break
      }
    }
    const s = new LiveVoiceSession({ callId: call.id, onEvent, onLevel: setLevel })
    session.current = s
    s.start()
    return () => { clearTimeout(endTimer); s.close(); session.current = null }
  }, [call.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const toggleMute = () => { const next = !muted; setMuted(next); session.current?.setMuted(next) }
  const toggleTyping = () => {
    session.current?.setTyping(!typing)
    if (!typing && mode === 'hearing') setMode('listening')
    setTyping(!typing)
  }
  const submit = (e) => {
    e.preventDefault()
    const words = text.trim()
    if (!words) return
    if (session.current?.sendText(words)) {
      setCaption({ who: 'me', text: words, pending: true })
      setText('')
    } else toast('Still connecting - try again in a moment.', { error: true })
  }

  const active = mode === 'hearing' ? Math.max(level, 0.35) : mode === 'listening' ? level : mode === 'speaking' ? 0.5 : 0.05
  const bars = Array.from({ length: 9 }, (_, i) => 6 + Math.round(active * 22 * (0.6 + Math.abs(Math.sin(i * 1.7 + elapsed)) * 0.4)))
  // Only exceptional states get words; normal turn-taking is shown by the caption and the level bars.
  // Muting is shown by the mute button alone, so the caption keeps following the conversation.
  const notice = mode === 'ended' ? 'Call ended' : mode === 'reconnecting' ? 'Reconnecting…' : mode === 'starting' ? 'Connecting…' : ''

  return (
    <div className="call-overlay" role="dialog" aria-label="Call with assistant">
      <span className={mode === 'speaking' ? 'pulse-ring' : ''}><Avatar name={call.assistant_name} size="xl" /></span>
      <div>
        <div className="who">{call.assistant_name}</div>
        <div className="state mt-4">{call.direction === 'assistant_outbound' ? 'Calling on behalf of' : 'Answering for'} {call.other?.name} · {duration(elapsed)}</div>
      </div>
      <div className="level" aria-hidden="true">{bars.map((h, i) => <span key={i} style={{ height: h }} />)}</div>
      {notice ? <div className="call-caption status" aria-live="polite"><span className="call-caption-text">{notice}</span></div> : <CallCaption caption={caption} />}
      {typing && mode !== 'ended' && (
        <form className="row" style={{ width: 'min(560px, 100%)' }} onSubmit={submit}>
          <input className="input" value={text} onChange={(e) => setText(e.target.value)} aria-label="Type what you want to say" placeholder="Microphone paused · Type here" autoFocus
            style={{ background: 'transparent', color: 'inherit', borderColor: 'currentColor' }} />
          <button className="call-btn" style={{ width: 40, height: 40 }} aria-label="Send"><Send size={18} /></button>
        </form>
      )}
      <div className="call-actions">
        {!typing && <div><button className={`call-btn ${muted ? 'on' : ''}`} onClick={toggleMute} aria-label={muted ? 'Unmute' : 'Mute'}>{muted ? <MicOff /> : <Mic />}</button><div className="call-label">{muted ? 'Unmute' : 'Mute'}</div></div>}
        {mode === 'speaking' && (
          <div><button className="call-btn" onClick={() => session.current?.interrupt()} aria-label="Stop speaking"><Square /></button><div className="call-label">Stop</div></div>
        )}
        {(!typing || session.current?.hasMic) && <div><button className="call-btn" onClick={toggleTyping} aria-label={typing ? 'Return to voice' : 'Type instead'}>{typing ? <Mic /> : <Keyboard />}</button><div className="call-label">{typing ? 'Voice' : 'Type'}</div></div>}
        <div><button className="call-btn solid" onClick={() => { session.current?.close(); onEnd() }} aria-label="End call"><PhoneOff /></button><div className="call-label">End</div></div>
      </div>
    </div>
  )
}

/* Recorded turns: speak, it listens, it answers aloud (for browsers without live audio streaming). */
function TurnAssistantCall({ call, elapsed, onEnd }) {
  const toast = useToast()
  const [caption, setCaption] = useState(null)
  const [mode, setMode] = useState('starting') // starting | speaking | listening | thinking | ended
  const [typing, setTyping] = useState(false)
  const [text, setText] = useState('')
  const rec = useRecorder({ maxSeconds: 30 })
  const vad = useRef({ heard: false, lastLoud: 0, startedAt: 0 })
  const alive = useRef(true)

  const started = useRef(null)
  useEffect(() => {
    alive.current = true // re-arm after a remount
    return () => { alive.current = false; rec.cancel(); stopSpeaking() }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const say = async (result) => {
    if (!alive.current) return
    setMode('speaking')
    if (result.audio) {
      setCaption({ who: 'bot', text: revealed(result.reply, 0) })
      await playBase64(result.audio, (frac) => setCaption({ who: 'bot', text: revealed(result.reply, frac) }))
    }
    setCaption({ who: 'bot', text: result.reply })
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
    setCaption({ who: 'me', text: words || '', pending: true })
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

  const notice = mode === 'starting' ? 'Connecting…' : mode === 'ended' ? 'Call ended' : ''
  const bars = Array.from({ length: 9 }, (_, i) => 6 + Math.round((mode === 'listening' ? rec.level : mode === 'speaking' ? 0.5 : 0.05) * 22 * (0.6 + Math.abs(Math.sin(i * 1.7 + elapsed)) * 0.4)))

  return (
    <div className="call-overlay" role="dialog" aria-label="Call with assistant">
      <Avatar name={call.assistant_name} size="xl" />
      <div>
        <div className="who">{call.assistant_name}</div>
        <div className="state mt-4">{call.direction === 'assistant_outbound' ? 'Calling on behalf of' : 'Answering for'} {call.other?.name} · {duration(elapsed)}</div>
      </div>
      <div className="level" aria-hidden="true">{bars.map((h, i) => <span key={i} style={{ height: h }} />)}</div>
      {notice ? <div className="call-caption status" aria-live="polite"><span className="call-caption-text">{notice}</span></div> : <CallCaption caption={caption} />}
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
