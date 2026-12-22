import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Plus, RefreshCw, Search } from 'lucide-react'
import { TaskModal } from '../../components/TaskTools'
import { ErrorState, Field, Modal, PageLoader, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { fmtDateTime } from '../../lib/format'
import { useApi, useDebounced } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'
import '../../styles/case-board.css'

function Advance({ item, close, changed }) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const save = async () => {
    if (busy) return
    setBusy(true)
    try {
      await api('/cases/' + item.id + '/advance', { method: 'POST', body: { current: item.stage, target: item.next.key, note } })
      toast('Stage updated')
      changed()
      close()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <Modal title="Confirm next stage" onClose={busy ? undefined : close} footer={<>
    <button className="btn" disabled={busy} onClick={close}>Cancel</button>
    <button className="btn btn-primary" disabled={busy} onClick={save}>Update & notify client</button>
  </>}>
    <h3>{item.title}</h3>
    <p className="row wrap">{item.stage_label}<ArrowRight size={16} /><b>{item.next.label}</b></p>
    <p className="small muted">This updates the timeline and notifies {item.client}. Open tasks stay in place.</p>
    <Field label="Note for client (optional)"><textarea className="textarea" rows={3} value={note} maxLength={1000} onChange={e => setNote(e.target.value)} /></Field>
  </Modal>
}

export default function CaseBoard({ catalog }) {
  const [filters, setFilters] = useState({ query: '', mine: false, quiet_days: 0, practice_area: '', page: 1 })
  const change = patch => setFilters(f => ({ ...f, page: 1, ...patch }))
  const [task, setTask] = useState(null)
  const [moving, setMoving] = useState(null)
  const body = useDebounced(filters, 250)
  const { data, loading, error, reload } = useApi('/cases/board', { body })
  useEvent('case.updated', () => reload())
  useEvent('task.updated', () => reload())
  const groups = new Map()
  for (const item of data?.items || []) {
    const key = item.track + '/' + item.stage
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(item)
  }
  const columns = [...groups.values()].sort(([a], [b]) => a.track_label.localeCompare(b.track_label) || a.step - b.step)
  return <div className="col gap-16 case-board">
    <div className="row wrap gap-12">
      <div className="input-icon grow"><Search /><input className="input" type="search" aria-label="Search board" placeholder="Case, party, number or lead"
        maxLength={100} value={filters.query} onChange={e => change({ query: e.target.value })} /></div>
      <select className="select" aria-label="Practice area" value={filters.practice_area} onChange={e => change({ practice_area: e.target.value })}>
        <option value="">All practice areas</option>
        {catalog?.practice_areas.map(p => <option key={p.key} value={p.key}>{p.label}</option>)}
      </select>
      <select className="select" aria-label="Time since last activity" value={filters.quiet_days} onChange={e => change({ quiet_days: Number(e.target.value) })}>
        <option value="0">All activity</option>
        {[7, 14, 30, 60, 90].map(days => <option key={days} value={days}>Quiet for {days}+ days</option>)}
      </select>
      <label className="check"><input type="checkbox" checked={filters.mine} onChange={e => change({ mine: e.target.checked })} />Cases I lead</label>
      <button className="btn btn-icon" aria-label="Refresh board" onClick={() => reload()}><RefreshCw /></button>
    </div>
    <p className="small muted">Active matters grouped by stage. Quiet time counts days since the last case edit, timeline event or message in a linked conversation. Oldest activity first within each stage.</p>
    {error ? <ErrorState error={error} onRetry={reload} /> : loading || !data ? <PageLoader /> :
      !data.items.length ? <div className="card card-pad">No active matters on this page.</div> :
        <div className="board-lanes" role="region" aria-label="Case stages" tabIndex={0}>
          {columns.map(items => <section className="board-lane col gap-12" key={items[0].track + '/' + items[0].stage}>
            <header>
              <div className="tiny muted">{items[0].track_label} {items[0].step > 0 && '· Step ' + items[0].step}</div>
              <div className="row between"><h3>{items[0].stage_label}</h3><span className="badge">{items.length}</span></div>
            </header>
            {items.map(c => <article className="card card-pad col gap-12" key={c.id}>
              <Link className="board-title" to={'/lawyer/cases/' + c.id}>{c.title}</Link>
              <p className="small muted">{c.client} · Led by {c.lawyer}</p>
              <div className="row wrap small">
                {c.status === 'on_hold' && <span className="badge">On hold</span>}
                {c.priority === 'high' && <span className="badge badge-solid">High priority</span>}
                <span title={fmtDateTime(c.activity)}>{c.quiet_days > 0 ? c.quiet_days + (c.quiet_days === 1 ? ' day quiet' : ' days quiet') : 'Active today'}</span>
              </div>
              <Link className="link small" to={`/lawyer/cases/${c.id}?tab=tasks`}>{c.open_tasks} open tasks{!!c.overdue && ' · ' + c.overdue + ' overdue'}</Link>
              {c.due && <div className="small muted">Earliest due · {fmtDateTime(c.due)} IST</div>}
              <div className="row wrap">
                <button className="btn btn-sm" onClick={() => setTask(c)}><Plus />Follow up</button>
                {c.next && c.status === 'open' && <button className="btn btn-sm" onClick={() => setMoving(c)}>Next stage<ArrowRight /></button>}
              </div>
            </article>)}
          </section>)}
        </div>}
    {(filters.page > 1 || data?.more) && <div className="row wrap small">
      <button className="btn btn-sm" disabled={filters.page === 1 || loading} onClick={() => change({ page: filters.page - 1 })}>Previous</button>
      Page {filters.page} · 60 matters per page
      <button className="btn btn-sm" disabled={!data?.more || loading} onClick={() => change({ page: filters.page + 1 })}>Next</button>
    </div>}
    {moving && <Advance item={moving} close={() => setMoving(null)} changed={reload} />}
    {task && <TaskModal caseId={task.id} caseTitle={task.title} onClose={() => setTask(null)} onSaved={reload}
      initial={{ title: ('Follow up · ' + task.title).slice(0, 200), kind: 'callback', privateOnly: true,
        description: 'Review the latest case activity and confirm next steps with ' + task.client + '.', priority: task.priority }} />}
  </div>
}
