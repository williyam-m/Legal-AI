import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { ArrowUp, BookOpen, Gavel, ListChecks, RotateCcw, Sparkles, Square, X } from 'lucide-react'
import { api, readNdjson } from '../lib/api'
import { useAuth } from '../lib/auth'
import { DictateButton, ListenButton } from './Voice'
import { Markdown } from './ui'

const LAWYER_SUGGESTIONS = [
  "What's on my schedule this week?",
  'Which tasks are overdue?',
  'What is due today?',
  'What changed from CrPC 438 to the new law?',
  'Draft a short message to a client about an adjourned hearing',
]
const CLIENT_SUGGESTIONS = [
  'Show my open tasks',
  'How does a cheque bounce case work?',
  'What should I carry to a court hearing?',
  'What are my rights if the police arrest someone?',
  'How long does a mutual consent divorce take?',
]
const CASE_SUGGESTIONS = {
  lawyer: ['List the open tasks for this case', 'Summarise this case for me', 'What should I prepare for the next hearing?', 'List the documents we still need'],
  client: ['Prepare me for the next hearing', 'Explain where my case stands', 'What happens at the next stage?', 'What do I need to do now?'],
}

/** Conversation with the assistant (streamed). Used by the floating bar and inline panels. */
export function useAsk({ caseId } = {}) {
  const [messages, setMessages] = useState([])
  const [busy, setBusy] = useState(false)
  const ctrl = useRef(null)

  useEffect(() => () => { ctrl.current?.abort(); ctrl.current = null }, [])
  const ask = async (question) => {
    const q = question.trim()
    if (!q || busy) return
    const history = messages.filter((m) => m.text).map((m) => [m.role, m.text]).slice(-8)
    setMessages((xs) => [...xs, { role: 'user', text: q }, { role: 'assistant', text: '', sources: [], pending: true }])
    setBusy(true)
    const request = new AbortController()
    ctrl.current = request
    const update = (fn) => {
      if (ctrl.current !== request) return
      setMessages((xs) => {
        if (!xs.length) return xs
        const copy = xs.slice()
        copy[copy.length - 1] = fn(copy[copy.length - 1])
        return copy
      })
    }
    try {
      const res = await api('/assistant/ask', { method: 'POST', body: { question: q, case_id: caseId || null, history }, raw: true, signal: request.signal })
      await readNdjson(res, (ev) => {
        if (ev.type === 'sources') update((m) => ({ ...m, sources: ev.sources }))
        else if (ev.type === 'delta') update((m) => ({ ...m, text: m.text + ev.text }))
      })
    } catch (e) {
      if (e.name !== 'AbortError') update((m) => ({ ...m, text: m.text || e.message, error: true }))
    } finally {
      update((m) => ({ ...m, pending: false }))
      if (ctrl.current === request) { ctrl.current = null; setBusy(false) }
    }
  }
  const stop = () => ctrl.current?.abort()
  const reset = () => { stop(); ctrl.current = null; setBusy(false); setMessages([]) }
  return { messages, busy, ask, stop, reset }
}

export function AskThread({ messages, busy, suggestions, onPick, language, onNavigate }) {
  const { isLawyer } = useAuth()
  const caseId = caseIdFromPath(useLocation().pathname)
  const base = isLawyer ? '/lawyer' : '/client'
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [messages])
  if (!messages.length) {
    return (
      <div className="ai-suggest">
        <p className="muted small mb-8">Try asking</p>
        {suggestions.map((s) => <button key={s} onClick={() => onPick(s)}>{s}</button>)}
      </div>
    )
  }
  return (
    <>
      {messages.map((m, i) => (
        m.role === 'user'
          ? <div key={i} className="ai-msg user">{m.text}</div>
          : (
            <div key={i} className="ai-msg bot">
              {m.text ? (['tasks', 'hearings'].includes(m.sources?.[0]?.kind)
                ? <div className="prewrap">{m.text}</div>
                : <Markdown text={m.text} compact />)
                : m.pending ? <div className="typing"><span /><span /><span /></div> : <span className="muted">Response stopped</span>}
              {!m.pending && m.text && (
                <div className="row wrap mt-8 gap-4">
                  <ListenButton text={m.text} language={language} />
                  {m.sources?.map((s) => s.kind === 'hearings' && s.case_id ? (
                    <Link key="hearings" onClick={onNavigate} className="badge" to={base + '/cases/' + s.case_id + '?tab=hearings'}>
                      <Gavel />{s.title}
                    </Link>
                  ) : s.kind === 'tasks' ? (
                    <Link key="tasks" onClick={onNavigate} className="badge"
                      to={s.case_id || caseId ? base + '/cases/' + (s.case_id || caseId) + '?tab=tasks' : base + '/tasks?view=' + s.view}>
                      <ListChecks />{s.title}
                    </Link>
                  ) : (
                    <Link key={s.slug} to={`/guides/${s.slug}`} className="badge"><BookOpen />{s.title}</Link>
                  ))}
                </div>
              )}
            </div>
          )
      ))}
      {busy && null}
      <div ref={end} />
    </>
  )
}

export function AskInput({ onAsk, busy, onStop, placeholder = 'Ask anything…', language, autoFocus }) {
  const [text, setText] = useState('')
  const ref = useRef(null)
  useEffect(() => { if (autoFocus) ref.current?.focus() }, [autoFocus])
  const submit = () => { if (text.trim() && !busy) { onAsk(text); setText('') } }
  return (
    <div className="composer">
      <textarea ref={ref} rows={1} value={text} placeholder={placeholder} aria-label="Ask the assistant"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }} />
      <DictateButton language={language} onText={(t) => setText((v) => (v ? `${v} ${t}` : t))} />
      {busy
        ? <button className="btn btn-icon btn-sm" onClick={onStop} aria-label="Stop"><Square size={14} /></button>
        : <button className="btn btn-primary btn-icon btn-sm" onClick={submit} disabled={!text.trim()} aria-label="Send"><ArrowUp /></button>}
    </div>
  )
}

function caseIdFromPath(pathname) {
  const m = pathname.match(/\/(?:lawyer|client)\/cases\/([0-9a-f-]{36})/)
  return m ? m[1] : null
}

/** Floating "Ask Legal AI" bar available on every signed-in page. */
export default function AIChatBar() {
  const { user, isLawyer } = useAuth()
  const location = useLocation()
  const caseId = caseIdFromPath(location.pathname)
  const [open, setOpen] = useState(false)
  const { messages, busy, ask, stop, reset } = useAsk({ caseId })
  const lastCase = useRef(caseId)

  useEffect(() => {
    if (lastCase.current !== caseId) { lastCase.current = caseId; reset() }
  }, [caseId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'j') { e.preventDefault(); setOpen((o) => !o) }
    }
    const onOpen = (e) => { setOpen(true); if (e.detail?.question) ask(e.detail.question) }
    window.addEventListener('keydown', onKey)
    window.addEventListener('legalai:ask', onOpen)
    return () => { window.removeEventListener('keydown', onKey); window.removeEventListener('legalai:ask', onOpen) }
  }) // eslint-disable-line react-hooks/exhaustive-deps

  if (location.pathname.includes('/messages')) return null
  const role = isLawyer ? 'lawyer' : 'client'
  const suggestions = caseId ? CASE_SUGGESTIONS[role] : isLawyer ? LAWYER_SUGGESTIONS : CLIENT_SUGGESTIONS
  const language = user?.preferred_language

  if (!open) {
    return (
      <button className="ai-fab" onClick={() => setOpen(true)} aria-label="Ask Legal AI">
        <Sparkles /><span>Ask Legal AI</span><span className="kbd" style={{ color: 'inherit', background: 'transparent', borderColor: 'currentColor', opacity: 0.6 }}>⌘J</span>
      </button>
    )
  }
  return (
    <section className="ai-panel" aria-label="Ask Legal AI">
      <div className="ai-head">
        <span className="brand-mark" style={{ width: 30, height: 30 }}><Sparkles size={16} /></span>
        <div className="grow">
          <b>Ask Legal AI</b>
          <div className="tiny muted">{caseId ? 'Answers use this case and Indian law guides' : isLawyer ? 'Your cases, schedule and Indian law' : 'Simple answers about Indian law'}</div>
        </div>
        {messages.length > 0 && <button className="btn btn-ghost btn-icon btn-sm" onClick={reset} aria-label="New conversation" title="New conversation"><RotateCcw /></button>}
        <button className="btn btn-ghost btn-icon btn-sm" onClick={() => setOpen(false)} aria-label="Close"><X /></button>
      </div>
      <div className="ai-body">
        <AskThread messages={messages} busy={busy} suggestions={suggestions} onNavigate={() => setOpen(false)} onPick={ask} language={language} />
      </div>
      <div className="ai-foot">
        <AskInput onAsk={ask} busy={busy} onStop={stop} language={language} autoFocus
          placeholder={caseId ? 'Ask about this case…' : 'Ask about a law, a case or your schedule…'} />
        <p className="tiny subtle mt-8" style={{ textAlign: 'center' }}>General information, not legal advice. In an emergency call 112.</p>
      </div>
    </section>
  )
}

export function askLegalAI(question) {
  window.dispatchEvent(new CustomEvent('legalai:ask', { detail: { question } }))
}
