/* Legal research: answers drawn only from numbered sources (legal guides, the old-to-new criminal law map and
   the practice's own matters), with every citation linked to the passage it relies on. */
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { BookOpenCheck, Copy, ExternalLink, FileText, Gavel, Globe, Library, RotateCcw, Scale, Search, Send } from 'lucide-react'
import { Empty, Field, Markdown, Tabs, useToast } from '../../components/ui'
import WebResearch from './WebResearch'
import { TemplateShelf } from '../../components/PracticeTools'
import { useMatters } from '../../components/Workspace'
import { api, readNdjson } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useCatalog, useStates } from '../../lib/hooks'

const SCOPES = [{ value: 'all', label: 'Law + my matters' }, { value: 'law', label: 'Law only' }, { value: 'matter', label: 'My matters only' }]
const KIND_ICON = { statute: Scale, guide: Library, matter: FileText }
const KIND_LABEL = { authority: 'Practice library', statute: 'Statute map', guide: 'Legal guide', matter: 'Your matter' }
const EXAMPLES = [
  'What is the limitation period for a cheque bounce complaint, and what must the notice contain?',
  'Which BNSS section now covers anticipatory bail, and what are the conditions?',
  'Can a tenant be evicted during the lock-in period under a leave and licence agreement?',
  'What are the grounds to set aside an arbitral award under Section 34?',
]

/** Render an answer with [n] markers turned into clickable citations. */
function CitedAnswer({ text, active, onCite }) {
  // Markdown first, then swap markers inside text nodes for buttons.
  const parts = text.split(/(\[\d{1,2}\])/g)
  if (parts.length === 1) return <Markdown text={text} />
  const blocks = text.split(/\n{2,}/)
  return (
    <div className="prose">
      {blocks.map((block, bi) => {
        const lines = block.split('\n')
        const isList = lines.every((l) => /^\s*([-*•]|\d+[.)])\s+/.test(l) || !l.trim())
        const render = (s, key) => s.split(/(\[\d{1,2}\]|\*\*[^*]+\*\*)/g).map((p, i) => {
          const m = p.match(/^\[(\d{1,2})\]$/)
          if (m) {
            const n = Number(m[1])
            return <button key={`${key}-${i}`} type="button" className={`cite ${active === n ? 'on' : ''}`} onClick={() => onCite(n)} aria-label={`Source ${n}`}>{n}</button>
          }
          if (p.startsWith('**') && p.endsWith('**')) return <strong key={`${key}-${i}`}>{p.slice(2, -2)}</strong>
          return p
        })
        if (isList) return <ul key={bi}>{lines.filter((l) => l.trim()).map((l, li) => <li key={li}>{render(l.replace(/^\s*([-*•]|\d+[.)])\s+/, ''), `${bi}-${li}`)}</li>)}</ul>
        const h = block.match(/^#{1,4}\s+(.*)/)
        if (h) return <h3 key={bi}>{render(h[1], bi)}</h3>
        return <p key={bi}>{render(lines.join(' '), bi)}</p>
      })}
    </div>
  )
}

export default function ResearchPage() {
  const toast = useToast()
  const { user } = useAuth()
  const catalog = useCatalog()
  const states = useStates()
  const matters = useMatters()
  const [mode, setMode] = useState('workspace')
  const [question, setQuestion] = useState('')
  const [scope, setScope] = useState('all')
  const [caseId, setCaseId] = useState('')
  const [jurisdiction, setJurisdiction] = useState('')
  const [language, setLanguage] = useState(user.preferred_language || 'en')
  const [thread, setThread] = useState([])   // { q, answer, sources, done, error }
  const [busy, setBusy] = useState(false)
  const [active, setActive] = useState(null) // { turn, n }
  const abort = useRef(null)
  const end = useRef(null)

  useEffect(() => () => abort.current?.abort(), [])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [thread.length])

  const ask = async (q) => {
    const text = (q ?? question).trim()
    if (text.length < 2 || busy) return
    setQuestion('')
    setBusy(true)
    const history = thread.filter((t) => t.done && !t.error).slice(-3).flatMap((t) => [['user', t.q], ['assistant', t.answer]])
    const idx = thread.length
    setThread((xs) => [...xs, { q: text, answer: '', sources: [], done: false }])
    const update = (patch) => setThread((xs) => xs.map((t, i) => (i === idx ? { ...t, ...(typeof patch === 'function' ? patch(t) : patch) } : t)))
    abort.current = new AbortController()
    try {
      const res = await api('/research/ask', {
        method: 'POST', raw: true, signal: abort.current.signal,
        body: { question: text, scope, case_id: caseId || undefined, history, language, jurisdiction: jurisdiction || undefined },
      })
      await readNdjson(res, (ev) => {
        if (ev.type === 'sources') update({ sources: ev.sources })
        else if (ev.type === 'delta') update((t) => ({ answer: t.answer + ev.text }))
      })
      update({ done: true })
    } catch (e) {
      if (e.name !== 'AbortError') { update({ done: true, error: e.message }); toast(e.message, { error: true }) }
    } finally { setBusy(false) }
  }

  const cite = (turn, n) => {
    setActive({ turn, n })
    document.getElementById(`src-${turn}-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }
  const openSource = async (s) => {
    if (s.link && typeof s.link === 'object' && s.link.document_id) {
      try { const d = await api(`/documents/${s.link.document_id}`); window.open(d.url, '_blank', 'noopener') } catch (e) { toast(e.message, { error: true }) }
    }
  }

  return (
    <div className="page wide" style={{ maxWidth: 1300 }}>
      <div className="page-head">
        <div><h1>Research</h1><p>Find legal sources and check the passages behind each answer.</p></div>
        <Link className="btn" to="/lawyer/authorities"><Library />Library & citation check</Link>
        {mode === 'workspace' && thread.length > 0 && <button className="btn" onClick={() => { abort.current?.abort(); setThread([]); setActive(null) }}><RotateCcw />New research</button>}
      </div>
      <Tabs value={mode} onChange={setMode} tabs={[
        { value: 'workspace', label: <><Library size={15} />Workspace</> },
        { value: 'web', label: <><Globe size={15} />Web search</> },
      ]} />
      <div className="mt-16" hidden={mode !== 'web'}>
        <WebResearch languages={catalog?.languages} preferred={user.preferred_language} />
      </div>
      <div className="mt-16" hidden={mode !== 'workspace'}>
      <div className="ws-grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 300px' }}>
        <div className="col gap-16">
          {thread.length === 0 ? (
            <div className="card card-pad col gap-12">
              <Empty icon={BookOpenCheck} title="What do you want to know?">Questions about Indian law, procedure and the new criminal laws - or about your own matters.</Empty>
              <div className="col gap-8">{EXAMPLES.map((e) => <button key={e} className="btn btn-ghost btn-wrap" onClick={() => ask(e)}><Search size={14} />{e}</button>)}</div>
            </div>
          ) : (
            <div className="research-thread">
              {thread.map((t, ti) => (
                <div key={ti} className="col gap-12">
                  <div className="research-q">{t.q}</div>
                  <div className="research-a card card-pad">
                    {!t.answer && !t.done && <span className="row small muted"><span className="spinner" />{t.sources.length ? `Reading ${t.sources.length} sources…` : 'Finding sources…'}</span>}
                    {t.answer && <CitedAnswer text={t.answer} active={active?.turn === ti ? active.n : null} onCite={(n) => cite(ti, n)} />}
                    {t.error && <div className="notice strong">{t.error}</div>}
                    {t.done && t.answer && (
                      <div className="row"><button className="btn btn-ghost btn-sm" onClick={() => navigator.clipboard?.writeText(t.answer).then(() => toast('Copied'))}><Copy />Copy</button>
                        <span className="tiny muted">Check the sources before relying on this answer.</span></div>
                    )}
                    {t.sources.length > 0 && (
                      <div className="col gap-8 mt-8">
                        <span className="label">Sources</span>
                        {t.sources.map((s) => {
                          const Icon = KIND_ICON[s.kind] || Gavel
                          const on = active?.turn === ti && active.n === s.n
                          return (
                            <div key={s.n} id={`src-${ti}-${s.n}`} className={`source-card ${on ? 'on' : ''}`}>
                              <div className="row gap-8">
                                <button type="button" className={`cite ${on ? 'on' : ''}`} onClick={() => setActive({ turn: ti, n: s.n })}>{s.n}</button>
                                <Icon size={14} /><b className="small grow ellipsis">{s.title}</b>
                                <span className="tiny muted nowrap">{KIND_LABEL[s.kind] || s.kind}{s.subtitle ? ` · ${s.subtitle}` : ''}</span>
                                {typeof s.link === 'string' && <Link className="btn btn-ghost btn-icon btn-sm" to={s.link} aria-label="Open source"><ExternalLink /></Link>}
                                {s.link && typeof s.link === 'object' && <button className="btn btn-ghost btn-icon btn-sm" onClick={() => openSource(s)} aria-label="Open document"><ExternalLink /></button>}
                              </div>
                              {on && <div className="cite-quote">{s.passage}</div>}
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              <div ref={end} />
            </div>
          )}
          <div className="card card-pad">
            <TemplateShelf kind="prompt" title="Practice prompts" value={{ prompt: question }} disabled={question.trim().length < 2} onChoose={t => setQuestion(t.prompt)} />
          </div>
          <form className="card card-pad col gap-8" style={{ position: 'sticky', bottom: 16 }} onSubmit={(e) => { e.preventDefault(); ask() }}>
            <textarea className="textarea" rows={2} maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask() } }}
              placeholder={thread.length ? 'Ask a follow-up…' : 'e.g. What must a Section 138 notice contain, and by when must it be sent?'} />
            <div className="row between"><span className="tiny muted">Enter to send · Shift+Enter for a new line</span>
              <button className="btn btn-primary" disabled={busy || question.trim().length < 2}>{busy ? <span className="spinner" /> : <Send />}Ask</button></div>
          </form>
        </div>
        <aside className="ws-side">
          <div className="card card-pad col gap-12">
            <h3>Search in</h3>
            <div className="col gap-4">{SCOPES.map((s) => <label key={s.value} className="check row gap-8 small"><input type="radio" name="scope" checked={scope === s.value} onChange={() => setScope(s.value)} />{s.label}</label>)}</div>
            <Field label="Matter (optional)" hint="Answers apply the law to this case's facts.">
              <select className="select" value={caseId} onChange={(e) => setCaseId(e.target.value)}>
                <option value="">Any</option>
                {matters.cases.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
              </select>
            </Field>
            <Field label="State (optional)">
              <select className="select" value={jurisdiction} onChange={(e) => setJurisdiction(e.target.value)}>
                <option value="">All India</option>
                {(states || []).map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}
              </select>
            </Field>
            <Field label="Answer in">
              <select className="select" value={language} onChange={(e) => setLanguage(e.target.value)}>
                {(catalog?.languages || [{ code: 'en', label: 'English' }]).map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
              </select>
            </Field>
          </div>
          <p className="tiny muted">Answers never cite a source that isn't listed. If the sources don't cover the question, the answer says so.</p>
        </aside>
      </div>
      </div>
    </div>
  )
}
