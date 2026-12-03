import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft, ArrowRightLeft, ArrowUp, Bot, Briefcase, CheckCheck, FileText, MessageSquare, Mic, Paperclip, Phone, PhoneIncoming,
  PhoneMissed, Trash2, UserRound, Video,
} from 'lucide-react'
import { useCalls } from '../../components/Calls'
import { ListenButton } from '../../components/Voice'
import { Avatar, Empty, Markdown, Segmented, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { dayKey, duration, fmtTime, relativeDay, timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { rt, useEvent } from '../../lib/realtime'
import { useRecorder, voiceSupported } from '../../lib/voice'

function ConversationList({ items, activeId, onPick, isLawyer }) {
  if (!items.length) {
    return <Empty icon={MessageSquare} title="No conversations yet">
      {isLawyer ? 'Accept a consultation request or add a client to start chatting.' : 'Find a lawyer and send a consultation request to start chatting.'}
    </Empty>
  }
  return items.map((c) => (
    <div key={c.id} className={`conv-item ${c.id === activeId ? 'on' : ''}`} onClick={() => onPick(c.id)} role="button" tabIndex={0}
      onKeyDown={(e) => { if (e.key === 'Enter') onPick(c.id) }}>
      <Avatar name={c.other.name} initials={c.other.initials} online={c.other.online} />
      <div className="grow">
        <div className="row between gap-4">
          <b className="ellipsis">{c.other.name}</b>
          <span className="tiny subtle nowrap">{c.last_message_at ? timeAgo(c.last_message_at) : ''}</span>
        </div>
        <div className="row between gap-4 mt-4">
          <span className="small muted ellipsis">{c.last_message_preview || 'No messages yet'}</span>
          {c.unread > 0 && <span className="unread">{c.unread}</span>}
        </div>
      </div>
    </div>
  ))
}

function MessageBody({ m, mine, language }) {
  if (m.kind === 'voice') {
    return (
      <div className="col gap-4">
        <div className="voice-note"><Mic size={16} /><audio controls preload="none" src={m.audio_url} /><span className="tiny">{duration(Math.round(m.audio_seconds || 0))}</span></div>
        {m.meta?.transcribing ? <span className="tiny" style={{ opacity: 0.7 }}>Writing out the voice note…</span>
          : m.body ? <span className="small" style={{ opacity: 0.85 }}>“{m.body}”</span> : null}
      </div>
    )
  }
  if (m.sender_type === 'assistant') return <Markdown text={m.body} compact />
  return <span className="prewrap">{m.body}</span>
}

function Thread({ convId, onBack, onChanged, onMoved }) {
  const { user, isLawyer } = useAuth()
  const toast = useToast()
  const calls = useCalls()
  const { data: conv, reload: reloadConv, setData: setConv } = useApi(`/conversations/${convId}`)
  const [messages, setMessages] = useState([])
  const [hasMore, setHasMore] = useState(false)
  const [text, setText] = useState('')
  const [typing, setTyping] = useState(null)
  const [sending, setSending] = useState(false)
  const body = useRef(null)
  const fileInput = useRef(null)
  const lastTyping = useRef(0)
  const rec = useRecorder({ maxSeconds: 120 })

  const scrollDown = (smooth = false) => requestAnimationFrame(() => body.current?.scrollTo({ top: 1e9, behavior: smooth ? 'smooth' : 'auto' }))
  const markRead = () => api(`/conversations/${convId}/read`, { method: 'POST' }).then(() => window.dispatchEvent(new Event('legalai:counts'))).catch(() => {})

  useEffect(() => {
    setMessages([]); setText('')
    api(`/conversations/${convId}/messages`, { query: { limit: 40 } }).then((r) => {
      setMessages(r.items); setHasMore(r.has_more); scrollDown(); markRead()
    })
  }, [convId]) // eslint-disable-line react-hooks/exhaustive-deps

  const loadOlder = async () => {
    if (!messages.length) return
    const el = body.current
    const before = el.scrollHeight
    const r = await api(`/conversations/${convId}/messages`, { query: { before: messages[0].created_at, limit: 40 } })
    setMessages((xs) => [...r.items, ...xs]); setHasMore(r.has_more)
    requestAnimationFrame(() => { el.scrollTop = el.scrollHeight - before })
  }

  useEvent('message.new', (m) => {
    if (m.conversation_id !== convId) return
    setMessages((xs) => (xs.some((x) => x.id === m.id) ? xs : [...xs, m]))
    if (m.sender_type !== 'client' || m.sender_id !== user.id) setTyping(null)
    scrollDown(true)
    if (m.sender_id !== user.id) markRead()
  })
  useEvent('message.updated', (m) => { if (m.conversation_id === convId) setMessages((xs) => xs.map((x) => (x.id === m.id ? m : x))) })
  useEvent('typing', (t) => {
    if (t.conversation_id !== convId) return
    setTyping(t.user_id === 'assistant' ? 'assistant' : 'person')
    clearTimeout(window.__nyTyping)
    window.__nyTyping = setTimeout(() => setTyping(null), t.user_id === 'assistant' ? 20000 : 4000)
    scrollDown(true)
  })
  useEvent('conversation.read', (r) => { if (r.conversation_id === convId) setConv((c) => (c ? { ...c, other_last_read_at: r.read_at } : c)) })
  useEvent('presence.updated', (p) => { if (conv && p.user_id === conv.other.id) setConv((c) => ({ ...c, other: { ...c.other, online: p.online } })) })
  // A handover moves this thread to a colleague (or merges it into theirs): follow it.
  useEvent('handover.updated', (h) => { if (h.status === 'completed' && conv && h.client_id === conv.client_id) onMoved?.(h) })

  const send = async () => {
    const value = text.trim()
    if (!value || sending) return
    setSending(true)
    setText('')
    try {
      const m = await api(`/conversations/${convId}/messages`, { method: 'POST', body: { body: value } })
      setMessages((xs) => (xs.some((x) => x.id === m.id) ? xs : [...xs, m]))
      scrollDown(true)
      onChanged()
    } catch (e) { toast(e.message, { error: true }); setText(value) } finally { setSending(false) }
  }

  const onType = (v) => {
    setText(v)
    if (Date.now() - lastTyping.current > 2500) { lastTyping.current = Date.now(); rt.send({ type: 'typing', conversation_id: convId }) }
  }

  const sendVoice = async () => {
    const r = await rec.stop()
    if (!r || r.seconds < 1) return
    const form = new FormData()
    form.append('file', r.blob, `voice.${r.mime.includes('ogg') ? 'ogg' : r.mime.includes('mp4') ? 'm4a' : 'webm'}`)
    form.append('seconds', String(r.seconds.toFixed(1)))
    try {
      const m = await api(`/conversations/${convId}/voice`, { method: 'POST', form })
      setMessages((xs) => (xs.some((x) => x.id === m.id) ? xs : [...xs, m]))
      scrollDown(true)
    } catch (e) { toast(e.message, { error: true }) }
  }

  const upload = async (file) => {
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    form.append('conversation_id', convId)
    toast('Uploading…')
    try {
      const doc = await api('/documents', { method: 'POST', form })
      toast(`${doc.name} shared`)
    } catch (e) { toast(e.message, { error: true }) }
  }

  const setMode = async (mode) => {
    try { setConv(await api(`/conversations/${convId}`, { method: 'PATCH', body: { assistant_mode: mode } })) } catch (e) { toast(e.message, { error: true }) }
  }

  const grouped = useMemo(() => {
    const out = []
    let lastDay = null
    for (const m of messages) {
      const k = dayKey(m.created_at)
      if (k !== lastDay) { out.push({ sep: relativeDay(m.created_at), key: `d-${k}` }); lastDay = k }
      out.push(m)
    }
    return out
  }, [messages])

  if (!conv) return <div className="thread"><div className="empty"><span className="spinner" /></div></div>
  const lastMine = [...messages].reverse().find((m) => m.sender_id === user.id)
  const seen = lastMine && conv.other_last_read_at && new Date(conv.other_last_read_at) >= new Date(lastMine.created_at)
  const casesPath = isLawyer ? '/lawyer/cases' : '/client/cases'

  return (
    <div className="thread">
      <div className="thread-head">
        <button className="btn btn-ghost btn-icon btn-sm menu-btn" style={{ display: 'inline-flex' }} onClick={onBack} aria-label="Back"><ArrowLeft /></button>
        <Avatar name={conv.other.name} initials={conv.other.initials} online={conv.other.online} />
        <div className="grow">
          <div className="row gap-4" style={{ minWidth: 0 }}><b className="ellipsis">{conv.other.name}</b>{conv.other.role === 'staff' && <span className="badge">Support team</span>}</div>
          <div className="tiny muted">
            {conv.other.online ? 'Online' : 'Offline'}
            {!isLawyer && conv.lawyer_availability && conv.lawyer_availability !== 'available' && ` · ${conv.lawyer_availability === 'busy' ? 'Busy' : 'Away'} - ${conv.assistant_name} may reply`}
            {conv.engagement_status === 'requested' && ' · Request pending'}
          </div>
        </div>
        {isLawyer && (
          <div className="row gap-4 hide-sm" title="Who replies when you're away">
            <Bot size={15} className="muted" />
            <Segmented value={conv.assistant_mode} onChange={setMode}
              options={[{ value: 'auto', label: 'Auto' }, { value: 'on', label: 'Always' }, { value: 'off', label: 'Off' }]} />
          </div>
        )}
        {conv.case_id && <Link to={`${casesPath}/${conv.case_id}`} className="btn btn-ghost btn-icon hide-sm" aria-label="Open case" title="Open case"><Briefcase /></Link>}
        {isLawyer && <Link to={`/lawyer/clients/${conv.client_id}`} className="btn btn-ghost btn-icon hide-sm" aria-label="Client details" title="Client details"><UserRound /></Link>}
        <button className="btn btn-icon" onClick={() => calls.start(convId, { video: true })} aria-label="Video call" title="Video call" disabled={conv.engagement_status === 'declined'}><Video /></button>
        <button className="btn btn-icon" onClick={() => calls.start(convId)} aria-label="Call" title="Voice call" disabled={conv.engagement_status === 'declined'}><Phone /></button>
      </div>
      <div className="thread-body" ref={body}>
        {hasMore && <button className="btn btn-sm btn-ghost" style={{ alignSelf: 'center' }} onClick={loadOlder}>Load earlier messages</button>}
        {grouped.map((m) => {
          if (m.sep) return <div key={m.key} className="day-sep">{m.sep}</div>
          if (m.sender_type === 'system') {
            const Icon = m.kind === 'call' ? (m.meta?.call_media === 'video' ? Video : m.meta?.call_status === 'ended' ? PhoneIncoming : PhoneMissed) : m.meta?.kind === 'handover' ? ArrowRightLeft : CheckCheck
            return <div key={m.id} className="sys-msg"><Icon />{m.body}<span className="subtle">· {fmtTime(m.created_at)}</span></div>
          }
          const mine = m.sender_id === user.id
          const assistant = m.sender_type === 'assistant'
          return (
            <div key={m.id} className="col" style={{ gap: 0, alignItems: mine ? 'flex-end' : 'flex-start' }}>
              <div className={`bubble-row ${mine ? 'mine' : ''}`}>
                <div className={`bubble ${assistant ? 'assistant' : ''}`}>
                  {assistant && <div className="bubble-who"><Bot />{m.sender_name}{isLawyer ? ' · on your behalf' : ''}</div>}
                  <MessageBody m={m} mine={mine} />
                </div>
                {assistant && m.body && <ListenButton text={m.body} language={m.meta?.language} />}
              </div>
              <div className="bubble-meta">{fmtTime(m.created_at)}{mine && m.id === lastMine?.id && seen ? ' · Seen' : ''}</div>
            </div>
          )
        })}
        {typing && <div className="bubble-row"><div className="bubble"><div className="bubble-who">{typing === 'assistant' ? <><Bot />{conv.assistant_name}</> : conv.other.name}</div><div className="typing" style={{ padding: 0 }}><span /><span /><span /></div></div></div>}
      </div>
      <div className="thread-foot">
        {rec.recording ? (
          <div className="composer">
            <div className="rec"><span className="rec-dot" /><b>Recording</b><span className="muted">{duration(rec.seconds)}</span>
              <div className="level" style={{ height: 20 }}>{Array.from({ length: 12 }, (_, i) => <span key={i} style={{ height: 4 + rec.level * 16 * (0.5 + ((i * 7) % 5) / 8), background: 'var(--fg)' }} />)}</div>
            </div>
            <button className="btn btn-ghost btn-icon btn-sm" onClick={rec.cancel} aria-label="Discard"><Trash2 /></button>
            <button className="btn btn-primary btn-icon btn-sm" onClick={sendVoice} aria-label="Send voice message"><ArrowUp /></button>
          </div>
        ) : (
          <div className="composer">
            <button className="btn btn-ghost btn-icon btn-sm" onClick={() => fileInput.current?.click()} aria-label="Share a document" title="Share a document"><Paperclip /></button>
            <input ref={fileInput} type="file" hidden accept=".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff,.docx,.txt" onChange={(e) => { upload(e.target.files[0]); e.target.value = '' }} />
            <textarea rows={1} placeholder="Write a message…" value={text} aria-label="Message"
              onChange={(e) => onType(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} />
            {voiceSupported() && !text.trim() && (
              <button className="btn btn-ghost btn-icon btn-sm" aria-label="Record a voice message" title="Voice message"
                onClick={() => rec.start().catch(() => toast("Couldn't use the microphone.", { error: true }))}><Mic /></button>
            )}
            <button className="btn btn-primary btn-icon btn-sm" disabled={!text.trim() || sending} onClick={send} aria-label="Send"><ArrowUp /></button>
          </div>
        )}
        {!isLawyer && conv.engagement_status === 'requested' && <p className="tiny muted mt-8">Your request is waiting for the lawyer. You can keep adding details here.</p>}
      </div>
    </div>
  )
}

export default function Messages() {
  const { isLawyer } = useAuth()
  const [params, setParams] = useSearchParams()
  const active = params.get('c')
  const { data, reload } = useApi('/conversations')
  const items = data || []

  useEffect(() => {
    if (!active && items.length && window.innerWidth > 860) setParams({ c: items[0].id }, { replace: true })
  }, [items.length]) // eslint-disable-line react-hooks/exhaustive-deps

  useEvent('message.new', () => reload())
  useEvent('presence.updated', () => reload())
  useEvent('conversation.read', () => reload())

  return (
    <div className={`messenger ${active ? 'has-thread' : ''}`}>
      <div className="conv-list">
        <div className="row between" style={{ padding: '16px 16px 8px' }}><b>Conversations</b><span className="tiny muted">{items.length}</span></div>
        {data ? <ConversationList items={items} activeId={active} isLawyer={isLawyer} onPick={(id) => setParams({ c: id })} /> : <div className="empty"><span className="spinner" /></div>}
      </div>
      {active ? <Thread key={active} convId={active} onBack={() => setParams({})} onChanged={reload}
        onMoved={async (h) => {
          const list = await reload()
          const still = (list || []).some((c) => c.id === active)
          if (!still) setParams(h.conversation_id && (list || []).some((c) => c.id === h.conversation_id) ? { c: h.conversation_id } : {}, { replace: true })
        }} />
        : <div className="thread"><Empty icon={FileText} title="Select a conversation">Pick someone on the left to see your messages.</Empty></div>}
    </div>
  )
}
