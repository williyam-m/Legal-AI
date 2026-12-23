import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  CalendarClock, CalendarDays, CalendarOff, CheckCircle2, ChevronLeft, ChevronRight,
  CircleAlert, Clock, FileCheck2, Flag, Gavel, ListChecks, Plus, RefreshCw, Search, X,
} from 'lucide-react'
import { TaskList, TaskModal } from '../../components/TaskTools'
import { Empty, ErrorState, PageLoader } from '../../components/ui'
import { useAuth } from '../../lib/auth'
import { fmtDate, fmtTime, plural, relativeDay } from '../../lib/format'
import { useApi, useDebounced } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const VIEWS = [
  ['open', 'All open', ListChecks], ['overdue', 'Overdue', CircleAlert], ['today', 'Due today', Clock],
  ['upcoming', 'Next 7 days', CalendarDays], ['undated', 'No date', CalendarOff], ['done', 'Completed', CheckCircle2],
]

function Pagination({ data, onChange }) {
  const pages = Math.ceil(data.total / data.limit)
  if (pages < 2) return null
  return (
    <div className="row between task-pagination">
      <button className="btn btn-sm" disabled={data.page === 1} onClick={() => onChange(data.page - 1)}><ChevronLeft />Previous</button>
      <span className="small">Page {data.page} of {pages}</span>
      <button className="btn btn-sm" disabled={data.page === pages} onClick={() => onChange(data.page + 1)}>Next<ChevronRight /></button>
    </div>
  )
}

function HearingList({ data, isLawyer, onAdd, onReview, base }) {
  if (!data.total) return (
    <Empty icon={Gavel} title="No hearings in the next 14 days" action={<Link to={`${base}/calendar`} className="btn">View calendar</Link>}>
      Scheduled hearings appear here with open work for each case.
    </Empty>
  )
  return (
    <ul className="prep-list">
      {data.items.map((h) => (
        <li className="prep-row" key={h.id}>
          <div className="prep-date">
            <span>{relativeDay(h.starts_at)}</span>
            <b>{fmtTime(h.starts_at)}</b>
            <span>{fmtDate(h.starts_at, { weekday: false })} IST</span>
          </div>
          <div className="task-content">
            <Link className="prep-title" to={`${base}/cases/${h.case_id}?tab=hearings`}>{h.title}</Link>
            <p className="small">{[h.case_number, h.purpose].filter(Boolean).join(' · ')}</p>
            <p className="small muted">{[h.court, h.court_hall && `Hall ${h.court_hall}`].filter(Boolean).join(' · ')}</p>
            <div className="prep-signals">
              {h.overlap && <span className="task-alert"><CalendarClock size={14} />Lead lawyer has a calendar overlap</span>}
              <span>{isLawyer ? (h.client_must_attend ? 'Client must attend' : 'Client attendance optional') : (h.client_must_attend ? 'You must attend' : 'Attendance optional')}</span>
              {h.linked > 0 && <span>{h.linked} linked to this hearing</span>}
              {h.review > 0 && <span>{h.review} awaiting practice review</span>}
              {h.overdue > 0 && <span className="task-alert">{h.overdue} overdue</span>}
              {h.documents > 0 && <span>{plural(h.documents, 'document request')}</span>}
              {h.due_after > 0 && <span>{h.due_after} due at or after hearing</span>}
              {h.undated > 0 && <span>{h.undated} without a date</span>}
            </div>
          </div>
          <div className="prep-actions">
            {h.pending > 0 ? <button className="btn btn-sm" onClick={() => onReview(h)}>{plural(h.pending, 'open task')}<ChevronRight /></button> : <span className="small muted">No open tasks</span>}
            {isLawyer && <button className="btn btn-ghost btn-sm" onClick={() => onAdd(h)}><Plus />Add task</button>}
          </div>
        </li>
      ))}
    </ul>
  )
}

export default function TaskWorkspace() {
  const { isLawyer } = useAuth()
  const base = isLawyer ? '/lawyer' : '/client'
  const [params, setParams] = useSearchParams()
  const prep = params.get('view') === 'hearings'
  const [view, label] = params.get('view') === 'review' ? ['review', 'File review'] : VIEWS.find(([v]) => v === params.get('view')) || VIEWS[0]
  const [q, setQ] = useState('')
  const [assignee, setAssignee] = useState(isLawyer && ['mine', 'lawyer'].includes(params.get('assignee')) ? params.get('assignee') : '')
  const [high, setHigh] = useState(false)
  const [hearingId, setHearingId] = useState(null)
  const [page, setPage] = useState(1)
  const [adding, setAdding] = useState(null)
  const term = useDebounced(q.trim())
  const { data, error, loading, reload } = useApi(
    prep ? '/tasks/hearings' : '/tasks/search',
    prep ? { query: { page } } : { body: { q: term, view, high_only: high, assignee: assignee || null, hearing_id: hearingId, page } },
  )
  const ready = data && (prep ? !data.counts : data.counts)
  const matter = hearingId && data?.hearing?.id === hearingId && data.hearing.status === 'scheduled' ? data.hearing : null
  const filtered = q.trim() || high || assignee || hearingId
  const reset = () => { setQ(''); setHigh(false); setAssignee(''); setHearingId(null); setPage(1) }
  const changeView = (next) => {
    setPage(1)
    setParams(next === 'open' ? {} : { view: next })
  }
  const refresh = useDebouncedRefresh(reload)
  useEvent('task.updated', refresh)
  useEvent('calendar.updated', refresh)
  useEvent('assistant.action', refresh)
  useEvent('handover.updated', refresh)
  useEvent('ready', refresh)
  return (
    <div className="page task-workspace">
      <div className="page-head">
        <div>
          <h1>{isLawyer ? 'Tasks' : 'To do'}</h1>
          <p>{isLawyer ? 'Practice work and client requests across your cases.' : 'See what your lawyers need and share documents here.'}</p>
        </div>
        <div className="row">
          {isLawyer && <Link className="btn" to="/lawyer/workflows">Workflows</Link>}
          <button className="btn btn-icon" aria-label="Refresh list" title="Refresh list" onClick={() => reload()}><RefreshCw /></button>
          {isLawyer && <button className="btn btn-primary" disabled={!prep && !!hearingId && !matter}
            onClick={() => setAdding(prep ? {} : matter || {})}><Plus />Add task</button>}
        </div>
      </div>
      <div className="task-mode">
        <button aria-pressed={!prep} onClick={() => { if (prep) changeView('open') }}><ListChecks />{isLawyer ? 'Task list' : 'My list'}</button>
        <button aria-pressed={prep} onClick={() => { reset(); changeView('hearings') }}><Gavel />Hearing prep</button>
      </div>
      {!prep && <>
        <div className="task-counts" role="group" aria-label="Filter by deadline">
          {VIEWS.map(([v, title, Icon]) => (
            <button key={v} aria-pressed={v === view} onClick={() => changeView(v)}>
              <span><Icon size={15} />{title}</span>
              <b className={v === 'overdue' && data?.counts?.overdue ? 'task-alert' : ''}>{data?.counts?.[v] ?? '–'}</b>
            </button>
          ))}
        </div>
        <div className="task-filters">
          <div className="input-icon"><Search /><input type="search" className="input" maxLength={100}
            aria-label="Search tasks" placeholder={isLawyer ? 'Search task, case, number or client' : 'Search task, case or number'}
            value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} /></div>
          {isLawyer && <select aria-label="Assigned to" className="select" value={assignee} onChange={(e) => { setAssignee(e.target.value); setPage(1) }}>
            <option value="">Everyone</option><option value="mine">Assigned to me</option><option value="lawyer">Practice</option><option value="client">Clients</option>
          </select>}
          {(view === 'review' || data?.review_total > 0) && <button className={`btn${view === 'review' ? ' btn-primary' : ''}`} aria-pressed={view === 'review'}
            onClick={() => changeView(view === 'review' ? 'open' : 'review')}><FileCheck2 />{isLawyer ? 'Review files' : 'In review'} · {data?.review_total ?? 0}</button>}
          <button className={`btn${high ? ' btn-primary' : ''}`} aria-pressed={high} onClick={() => { setHigh(!high); setPage(1) }}><Flag />High priority</button>
          {filtered && <button className="btn btn-ghost btn-sm" onClick={reset}>Clear filters</button>}
        </div>
        {matter && <button className="btn btn-sm btn-wrap mb-16" onClick={() => { setHearingId(null); setPage(1) }}>{matter.title} · {fmtDate(matter.starts_at)}, {fmtTime(matter.starts_at)} IST<X /></button>}
      </>}
      {error ? <ErrorState error={error} onRetry={reload} /> : !ready ? <PageLoader /> : !prep && hearingId && !matter ? (
        <Empty icon={Gavel} title="This hearing is no longer scheduled"
          action={<button className="btn" onClick={() => { reset(); changeView('hearings') }}>Review upcoming hearings</button>}>
          Check the current listing and its preparation tasks.
        </Empty>
      ) : (
        <section className="card" aria-busy={loading} inert={loading}>
          <div className="card-head wrap">
            <h3 aria-live="polite">{prep ? 'Next 14 days' : label} <span className="muted small">· {data.total}</span></h3>
            <span className="small muted">{loading ? 'Updating…' : prep ? 'Linked tasks and whole-case work' : view === 'upcoming' ? 'Seven days starting tomorrow · IST' : view === 'done' ? 'Most recent first' : 'Earliest deadline first · IST'}</span>
          </div>
          {prep ? <HearingList data={data} isLawyer={isLawyer} base={base} onAdd={setAdding}
            onReview={(h) => { reset(); setHearingId(h.id); changeView('open') }} />
            : !data.total ? <Empty icon={CheckCircle2} title={filtered ? 'No matching tasks' : view === 'open' ? 'No open tasks' : `No tasks · ${label.toLowerCase()}`}
                action={filtered ? <button className="btn btn-sm" onClick={reset}>Clear filters</button> : null}>
                {filtered ? 'Try a different search or remove a filter.' : isLawyer ? 'Add a task or review upcoming hearings.' : 'Your lawyer will add requests here.'}
              </Empty>
            : <TaskList tasks={data.items} showCase isLawyer={isLawyer} onChanged={reload} />}
          <Pagination data={data} onChange={setPage} />
        </section>
      )}
      {adding && <TaskModal caseId={adding.case_id} caseTitle={adding.title} hearing={adding} onClose={() => setAdding(null)}
        onSaved={() => { if (!prep) { reset(); changeView('open') } reload() }} />}
    </div>
  )
}

// Merge the bursts of socket events from a single transaction. Recheck time-sensitive buckets
// when returning to the tab and while the page is open across an IST day boundary.
function useDebouncedRefresh(reload) {
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    if (!revision) return
    const timer = setTimeout(() => reload(), 220)
    return () => clearTimeout(timer)
  }, [revision]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const tick = () => { if (!document.hidden) setRevision((n) => n + 1) }
    const timer = setInterval(tick, 60000)
    document.addEventListener('visibilitychange', tick)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', tick) }
  }, [])
  return () => setRevision((n) => n + 1)
}
