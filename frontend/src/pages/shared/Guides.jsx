import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, BookOpen, Clock, Phone, Search, Sparkles } from 'lucide-react'
import { AskInput, AskThread, useAsk } from '../../components/AIChatBar'
import { ListenButton } from '../../components/Voice'
import { Empty, ErrorState, Markdown, PageLoader } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import { useApi, useCatalog, useDebounced } from '../../lib/hooks'

/** Ask-a-question box: streams answers for signed-in users, invites others to sign up. */
function AskBox() {
  const { user } = useAuth()
  const { messages, busy, ask, stop } = useAsk()
  if (!user) {
    return (
      <div className="inline-ai card-pad row between wrap gap-12">
        <div className="row gap-12"><Sparkles /><div><b>Have a question about Indian law?</b><div className="small muted">Create a free account to ask the assistant in your language.</div></div></div>
        <Link to="/signup" className="btn btn-primary">Ask a question</Link>
      </div>
    )
  }
  return (
    <div className="inline-ai">
      <div className="card-head"><div className="row"><Sparkles size={16} /><h3>Ask a legal question</h3></div><span className="tiny muted">General information, not legal advice</span></div>
      <div className="card-body col gap-12" style={{ maxHeight: 520, overflowY: 'auto' }}>
        <AskThread messages={messages} busy={busy} language={user.preferred_language}
          suggestions={['What is the difference between bail and anticipatory bail?', 'My landlord is not returning my deposit. What can I do?', 'How do I file a consumer complaint online?']} onPick={ask} />
      </div>
      <div className="card-body" style={{ borderTop: '1px solid var(--line)' }}>
        <AskInput onAsk={ask} busy={busy} onStop={stop} language={user.preferred_language} placeholder="Type or speak your question…" />
      </div>
    </div>
  )
}

export function GuidesList({ base = '/guides', embedded = false }) {
  const catalog = useCatalog()
  const [category, setCategory] = useState('')
  const [q, setQ] = useState('')
  const dq = useDebounced(q, 300)
  const { data, error, loading, reload } = useApi('/knowledge/articles', { query: { category, q: dq } })
  return (
    <div className={embedded ? 'page' : 'container'} style={embedded ? undefined : { padding: '40px 0 80px' }}>
      <div className="page-head">
        <div>
          <h1 style={{ fontSize: embedded ? 26 : 34 }}>Know your rights</h1>
          <p>Short, practical guides to Indian law and court procedure - updated for BNS, BNSS and BSA.</p>
        </div>
      </div>
      <AskBox />
      <div className="row wrap mt-24 mb-16 gap-12">
        <div className="input-icon" style={{ flex: '1 1 260px' }}><Search /><input className="input" placeholder="Search guides" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="chips">
          <button className={`chip ${!category ? 'on' : ''}`} onClick={() => setCategory('')}>All</button>
          {data?.categories.map((c) => <button key={c.key} className={`chip ${category === c.key ? 'on' : ''}`} onClick={() => setCategory(c.key)}>{c.label}</button>)}
        </div>
      </div>
      {error ? <ErrorState error={error} onRetry={reload} /> : loading && !data ? <PageLoader /> : data.items.length === 0 ? <Empty icon={BookOpen} title="No guides match">Try another word.</Empty> : (
        <div className="grid-3">
          {data.items.map((a) => (
            <Link key={a.slug} to={`${base}/${a.slug}`} className="card card-pad card-link col">
              <span className="tiny muted">{a.category_label}</span>
              <h3 style={{ fontSize: 16 }}>{a.title}</h3>
              <p className="small muted clamp-3">{a.summary}</p>
              <span className="tiny subtle row gap-4" style={{ marginTop: 'auto' }}><Clock size={12} />{a.reading_minutes} min read</span>
            </Link>
          ))}
        </div>
      )}
      {catalog?.helplines && (
        <div className="card card-pad mt-32">
          <h3 className="mb-8">Helplines</h3>
          <div className="grid-3">
            {catalog.helplines.map((h) => <a key={h.number} href={`tel:${h.number}`} className="row gap-12"><Phone size={16} /><div><b>{h.number}</b><div className="small muted">{h.label}</div></div></a>)}
          </div>
        </div>
      )}
    </div>
  )
}

export function GuideDetail({ base = '/guides', embedded = false }) {
  const { slug } = useParams()
  const { data: a, error, loading, reload } = useApi(`/knowledge/articles/${slug}`)
  if (loading) return <div className={embedded ? 'page' : 'container'} style={{ padding: 40 }}><PageLoader /></div>
  if (error) return <div className="container"><ErrorState error={error} onRetry={reload} /></div>
  return (
    <div className={embedded ? 'page' : 'container narrow'} style={embedded ? { maxWidth: 860 } : { padding: '32px 0 80px' }}>
      <Link to={base} className="btn btn-ghost btn-sm mb-16"><ArrowLeft />All guides</Link>
      <span className="tiny muted">{a.category_label} · {a.reading_minutes} min read</span>
      <div className="row between gap-12 mt-8">
        <h1 style={{ fontSize: 32, letterSpacing: '-0.03em' }}>{a.title}</h1>
        <ListenButton text={`${a.title}. ${a.summary}. ${a.body}`} size="" />
      </div>
      <p className="muted mt-8" style={{ fontSize: 17 }}>{a.summary}</p>
      <hr style={{ margin: '24px 0' }} />
      <Markdown text={a.body} />
      <div className="notice mt-24"><BookOpen />This guide explains the law in general terms. For advice on your situation, speak to a lawyer.</div>
      {a.related.length > 0 && (
        <>
          <h3 className="mt-32 mb-8">Related guides</h3>
          <div className="grid-2">
            {a.related.map((r) => <Link key={r.slug} to={`${base}/${r.slug}`} className="card card-pad card-link"><b>{r.title}</b><p className="small muted mt-4 clamp-2">{r.summary}</p></Link>)}
          </div>
        </>
      )}
    </div>
  )
}
