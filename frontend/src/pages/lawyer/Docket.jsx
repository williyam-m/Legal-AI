import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, CalendarDays, RefreshCw } from 'lucide-react'
import { Empty, ErrorState, Field, PageLoader } from '../../components/ui'
import { dayKey, fmtDateTime, fmtTime } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

export default function Docket() {
  const [day, setDay] = useState(dayKey(new Date()))
  const [input, setInput] = useState('')
  const [text, setText] = useState('')
  const [tab, setTab] = useState('hearings')
  const [q, setQ] = useState('')
  const { data, loading, error, reload } = useApi('/docket', { body: { day, text }, enabled: !!day })
  useEvent('court.updated', () => reload())
  useEvent('case.updated', () => reload())
  const items = data?.day === day && !loading && !error ? data.items : []
  const filters = [
    ['hearings', 'Scheduled', m => m.hearings.length],
    ['matches', 'List matches', m => m.matches.length],
    ['pending', 'Records to review', m => m.pending],
    ['watching', 'Watching', m => m.watching],
    ['failed', 'Check failed', m => m.watching && (m.feed_failed || !data.configured)],
    ['all', 'All active', () => true],
  ]
  const rows = items.filter(filters.find(f => f[0] === tab)[2]).filter(m =>
    [m.title, m.case_number, m.cnr_number, m.court_name, ...m.hearings.map(h => h.court_name)].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
  if (tab === 'hearings') rows.sort((a,b) => a.hearings[0].starts_at.localeCompare(b.hearings[0].starts_at))
  return <section className="col gap-16" style={{ overflowWrap: 'anywhere' }}>
    <div className="card card-pad col gap-12">
      <div className="row between wrap"><h3>Court docket</h3>
        <button className="btn btn-sm" onClick={() => reload()}><RefreshCw />Refresh</button>
      </div>
      <div className="grid-2">
        <Field label="Hearing date (IST)"><input className="input" type="date" value={day} onChange={e => { setDay(e.target.value); setInput(''); setText(''); setTab('hearings') }} /></Field>
        <Field label="Find case or court"><input className="input" type="search" value={q} onChange={e => setQ(e.target.value)} /></Field>
      </div>
      <details>
        <summary style={{ cursor: 'pointer' }}>Compare a cause list</summary>
        <div className="col gap-8 mt-8">
          <Field label="Paste the list for the selected date" hint="Matches exact 16-character CNRs, including spaces and hyphens. Text is processed for this view only.">
            <textarea className="textarea" rows={4} maxLength={250000} value={input} onChange={e => { setInput(e.target.value); setText('') }} />
          </Field>
          <div className="row wrap">
            <button className="btn btn-primary" disabled={!day || !input.trim()} onClick={() => { setText(input); setQ(''); setTab('matches') }}>Match CNRs</button>
            <button className="btn" onClick={() => { setInput(''); setText(''); setTab('hearings') }}>Clear list</button>
          </div>
        </div>
      </details>
      <p className="small muted">The schedule shows saved hearings. Verify dates and listings with the court. A missing match does not mean a hearing was cancelled.</p>
      {text && data?.day === day && !loading && !error && <p className="notice small">{data.matched} of {data.recognized} distinct CNRs matched active cases. No hearings changed.</p>}
    </div>
    <div className="chips">{filters.map(([key, name, check]) => <button key={key} className={`chip ${key === tab ? 'on' : ''}`}
      onClick={() => setTab(key)}>{name} · {items.filter(check).length}</button>)}</div>
    {!day ? <p>Choose a date.</p> : loading ? <PageLoader /> : error ? <ErrorState error={error} onRetry={reload} />
      : rows.length === 0 ? <Empty icon={CalendarDays} title="No cases in this view" />
      : rows.map(m => <article key={m.id} className="card card-pad col gap-8">
        <div className="row between wrap">
          <h3>{m.title}</h3>
          <Link className="btn btn-sm" to={`/lawyer/cases/${m.id}?tab=hearings`}>Review case <ArrowRight /></Link>
        </div>
        <p className="small muted">{[m.case_number, m.cnr_number || 'No CNR', m.court_name].filter(Boolean).join(' · ')}</p>
        {m.hearings.map((h,i) => <div key={i} className="row wrap small">
          <b>{fmtTime(h.starts_at)}</b>{[h.court_name, h.court_hall, h.judge, h.purpose].filter(Boolean).join(' · ')}
        </div>)}
        <div className="row wrap small">
          {m.pending > 0 && <span className="badge badge-solid">{m.pending} records awaiting review</span>}
          {m.watching && <span>{!data.configured ? 'Provider unavailable' : m.feed_checked
            ? (m.feed_failed ? 'Check failed · ' : 'Checked · ') + fmtDateTime(m.feed_checked) : 'First check pending'}</span>}
          {text && !!m.matches.length && !m.hearings.length && <b>Listed without a scheduled hearing</b>}
          {text && !m.matches.length && !!m.hearings.length && <b>No matching CNR in pasted list</b>}
        </div>
        {m.matches.map((entry, i) => <p key={i} className="notice small">Line {entry.line} · {entry.excerpt}</p>)}
      </article>)}
  </section>
}
