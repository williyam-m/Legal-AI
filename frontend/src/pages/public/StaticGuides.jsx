/* "Know your rights" for the early-access build: the same guides as the API, shipped as static data
   (regenerate with `python3 scripts/export_guides.py`). No backend, sign-in or assistant needed. */
import { useMemo, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, BookOpen, Clock, Phone, Search, Sparkles } from 'lucide-react'
import { Empty, Markdown } from '../../components/ui'
import { useDebounced } from '../../lib/hooks'
import guides from '../../data/guides.json'

const BY_SLUG = Object.fromEntries(guides.articles.map((a) => [a.slug, a]))

function matches(a, q) {
  const needle = q.toLowerCase()
  return [a.title, a.summary, a.tags.join(' '), a.body].some((s) => s.toLowerCase().includes(needle))
}

function EarlyAccessCta() {
  return (
    <div className="inline-ai card-pad row between wrap gap-12">
      <div className="row gap-12"><Sparkles /><div><b>Have a question about Indian law?</b><div className="small muted">Ask the assistant in your language when Legal AI launches. Get early access and we'll let you know.</div></div></div>
      <Link to="/early-access" className="btn btn-primary">Get early access <ArrowRight /></Link>
    </div>
  )
}

export function StaticGuidesList() {
  const [category, setCategory] = useState('')
  const [q, setQ] = useState('')
  const dq = useDebounced(q.trim(), 200)
  const items = useMemo(
    () => guides.articles.filter((a) => (!category || a.category === category) && (!dq || matches(a, dq))),
    [category, dq],
  )
  return (
    <div className="container" style={{ padding: '40px 0 80px' }}>
      <div className="page-head">
        <div>
          <h1 style={{ fontSize: 34 }}>Know your rights</h1>
          <p>Short, practical guides to Indian law and court procedure - updated for BNS, BNSS and BSA.</p>
        </div>
      </div>
      <EarlyAccessCta />
      <div className="row wrap mt-24 mb-16 gap-12">
        <div className="input-icon" style={{ flex: '1 1 260px' }}><Search /><input className="input" placeholder="Search guides" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="chips">
          <button className={`chip ${!category ? 'on' : ''}`} onClick={() => setCategory('')}>All</button>
          {guides.categories.map((c) => <button key={c.key} className={`chip ${category === c.key ? 'on' : ''}`} onClick={() => setCategory(c.key)}>{c.label}</button>)}
        </div>
      </div>
      {items.length === 0 ? <Empty icon={BookOpen} title="No guides match">Try another word.</Empty> : (
        <div className="grid-3">
          {items.map((a) => (
            <Link key={a.slug} to={`/guides/${a.slug}`} className="card card-pad card-link col">
              <span className="tiny muted">{a.category_label}</span>
              <h3 style={{ fontSize: 16 }}>{a.title}</h3>
              <p className="small muted clamp-3">{a.summary}</p>
              <span className="tiny subtle row gap-4" style={{ marginTop: 'auto' }}><Clock size={12} />{a.reading_minutes} min read</span>
            </Link>
          ))}
        </div>
      )}
      <div className="card card-pad mt-32">
        <h3 className="mb-8">Helplines</h3>
        <div className="grid-3">
          {guides.helplines.map((h) => <a key={h.number} href={`tel:${h.number}`} className="row gap-12"><Phone size={16} /><div><b>{h.number}</b><div className="small muted">{h.label}</div></div></a>)}
        </div>
      </div>
    </div>
  )
}

export function StaticGuideDetail() {
  const { slug } = useParams()
  const a = BY_SLUG[slug]
  if (!a) return <Navigate to="/guides" replace />
  const related = guides.articles.filter((r) => r.category === a.category && r.slug !== a.slug).slice(0, 4)
  return (
    <div className="container narrow" style={{ padding: '32px 0 80px' }}>
      <Link to="/guides" className="btn btn-ghost btn-sm mb-16"><ArrowLeft />All guides</Link>
      <span className="tiny muted">{a.category_label} · {a.reading_minutes} min read</span>
      <h1 className="mt-8" style={{ fontSize: 32, letterSpacing: '-0.03em' }}>{a.title}</h1>
      <p className="muted mt-8" style={{ fontSize: 17 }}>{a.summary}</p>
      <hr style={{ margin: '24px 0' }} />
      <Markdown text={a.body} />
      <div className="notice mt-24"><BookOpen />This guide explains the law in general terms. For advice on your situation, speak to a lawyer.</div>
      {related.length > 0 && (
        <>
          <h3 className="mt-32 mb-8">Related guides</h3>
          <div className="grid-2">
            {related.map((r) => <Link key={r.slug} to={`/guides/${r.slug}`} className="card card-pad card-link"><b>{r.title}</b><p className="small muted mt-4 clamp-2">{r.summary}</p></Link>)}
          </div>
        </>
      )}
      <div className="mt-32"><EarlyAccessCta /></div>
    </div>
  )
}
