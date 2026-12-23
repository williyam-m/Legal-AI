import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowRight, Plus, Trash2 } from 'lucide-react'
import { CaseSelect, TemplateShelf } from '../../components/PracticeTools'
import { ErrorState, Field, Modal, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { addDays, dayKey, fmtDate, fmtDateTime, fromInputs } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const step = (title = '', days = 0, kind = 'other') => ({ title, days, kind, priority: 'normal', assignee: 'lawyer' })
const starters = [
  { name: 'Hearing preparation', steps: [step('Check the record and outstanding evidence', -7), step('Prepare the hearing bundle', -3, 'filing'), step('Confirm attendance and listing', -1, 'callback')] },
  { name: 'New matter', steps: [step('Check conflicts and confirm scope'), step('Collect instructions and existing papers', 1, 'document'), step('Review key dates with the client', 2, 'callback')] },
  { name: 'Contract renewal', steps: [step('Review the notice clause and renewal terms', -45), step('Confirm instructions on renewal', -35, 'callback'), step('Check notice and retain delivery proof', -30, 'filing')] },
]

const due = (anchor, s) => anchor && dayKey(addDays(fromInputs(anchor), Number(s.days)))
const display = value => value && fmtDate(value, { weekday: false, year: true })

export function RunHistory({ caseId, contractId, refresh }) {
  const { data, error, reload, loading } = useApi(`/cases/${caseId}/workflows`, { query: { contract_id: contractId }, deps: [refresh] })
  useEvent('task.updated', () => reload())
  if (loading) return <span className="spinner" />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!data?.length) return <p className="small muted">No workflows started yet.</p>
  return data.map(run => <details className="practice-run" key={run.id}>
    <summary><b>{run.name}</b> · {run.tasks.filter(t => t.status === 'done').length}/{run.tasks.length} done</summary>
    <p className="tiny muted mt-8">{run.actor} · {fmtDateTime(run.created_at)}</p>
    {run.tasks.map(t => <div className="small mt-8" key={t.id}>
      <span className="badge">{t.status}</span> {t.title}
      <div className="tiny muted">{t.assignee === 'client' ? 'Client' : 'Practice'} · {fmtDateTime(t.due_at) || 'Undated'}</div>
    </div>)}
    <Link className="btn btn-sm mt-8" to={`/lawyer/cases/${caseId}?tab=tasks`}>Manage tasks</Link>
  </details>)
}

export default function Workflows() {
  const [params, setParams] = useSearchParams()
  const id = params.get('case')
  const contractId = params.get('contract')
  const contract = useApi(contractId ? '/contracts/' + contractId : null)
  return <div className="page practice-page">
    <div className="page-head">
      <div><h1>Workflows</h1><p>Plan a set of tasks around a date and reuse it across cases.</p></div>
      <Link className="btn" to="/lawyer/tasks">All tasks <ArrowRight /></Link>
    </div>
    {contractId ? contract.error ? <ErrorState error={contract.error} onRetry={contract.reload} />
      : contract.data && <Link className="link" to={'/lawyer/contracts/' + contractId}>{contract.data.title} · {contract.data.case_title}</Link>
      : <CaseSelect caseId={id} onChange={next => setParams(next ? { case: next } : {})} />}
    {!contractId ? <Builder key={id} id={id} /> : contract.data?.id === contractId &&
      (contract.data.case_id === id && contract.data.stage !== 'archived'
        ? <Builder key={contractId} id={id} contract={contract.data} />
        : <p className="notice mt-16">Select an active contract from this case to plan tasks.</p>)}
  </div>
}

function Builder({ id, contract }) {
  const toast = useToast()
  const [name, setName] = useState('')
  const [steps, setSteps] = useState([step()])
  const [date, setDate] = useState(contract?.renewal || dayKey(new Date()))
  const [owner, setOwner] = useState('')
  const [hearingId, setHearingId] = useState('')
  const [preview, setPreview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [request, setRequest] = useState(() => crypto.randomUUID())
  const team = useApi('/team')
  const hearings = useApi(id ? `/cases/${id}/task-hearings` : null)
  const hearing = hearings.data?.find(h => h.id === hearingId)
  const anchor = hearing ? dayKey(hearing.starts_at) : date
  const clients = steps.filter(s => s.assignee === 'client').length
  const valid = steps.every(s => s.title.trim().length > 1 && s.days !== '' && Number.isInteger(Number(s.days)) && Math.abs(Number(s.days)) <= 730)
  const update = (i, patch) => setSteps(steps.map((s, j) => j === i ? { ...s, ...patch } : s))
  const apply = t => { setName(t.name); setSteps(t.steps) }
  const run = async () => {
    setBusy(true)
    try {
      await api(`/cases/${id}/workflows`, { method: 'POST', body: {
        name, anchor, steps, request_id: request, owner_id: owner || null, contract_id: contract?.id,
        hearing_id: hearing?.id, hearing_revision: hearing?.revision, confirm_client: clients > 0,
      } })
      toast('Workflow started')
      setPreview(false); setName(''); setSteps([step()]); setRequest(crypto.randomUUID()); setRefresh(n => n + 1)
    } catch (e) {
      toast(e.message, { error: true })
      if (e.status === 409) { setPreview(false); setHearingId(''); hearings.reload() }
    } finally { setBusy(false) }
  }
  return <div className="practice-columns mt-16">
    <section className="col gap-16">
      <div className="card card-pad col gap-12">
        <h3>Start from a routine</h3>
        <div className="chips">{starters.map(t => <button className="chip" key={t.name} onClick={() => apply(t)}>{t.name}</button>)}</div>
        <TemplateShelf kind="workflow" title="Practice workflows" value={{ steps }} disabled={!valid} onChoose={apply} />
      </div>
      <div className="card card-pad col gap-16">
        <Field label="Workflow name"><input className="input" maxLength={100} value={name} onChange={e => setName(e.target.value)} placeholder="Name this set of tasks" /></Field>
        {hearings.error && <ErrorState error={hearings.error} onRetry={hearings.reload} />}
        {!!hearings.data?.length && <Field label="Link to hearing"><select className="select" value={hearingId} onChange={e => setHearingId(e.target.value)}>
          <option value="">Use a date only</option>
          {hearings.data.map(h => <option key={h.id} value={h.id}>{fmtDateTime(h.starts_at)} · {h.purpose}</option>)}
        </select></Field>}
        <div className="grid-2">
          <Field label="Reference date (IST)"><input type="date" className="input" value={anchor} disabled={!!hearing} onChange={e => setDate(e.target.value)} /></Field>
          <Field label="Practice task owner"><select className="select" value={owner} onChange={e => setOwner(e.target.value)}>
            <option value="">Unassigned</option>{team.data?.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select></Field>
        </div>
        {team.error && <ErrorState error={team.error} onRetry={team.reload} />}
        <p className="small muted">Use negative days for preparation and positive days for follow-up. Deadlines fall at 5 PM IST, including weekends. Check each date against the record.</p>
        {steps.map((s, i) => <div className="workflow-step col gap-8" key={i}>
          <div className="row"><b className="small">{i+1}</b>
            <input className="input grow" aria-label={`Task ${i+1}`} value={s.title} maxLength={200} placeholder="Task title" onChange={e => update(i, { title: e.target.value })} />
            <button className="btn btn-icon btn-ghost" disabled={steps.length === 1} aria-label={`Remove task ${i+1}`} onClick={() => setSteps(steps.filter((_, j) => i !== j))}><Trash2 /></button>
          </div>
          <div className="workflow-fields">
            <Field label="Days"><input type="number" className="input" value={s.days} min="-730" max="730" onChange={e => update(i, { days: e.target.value })} /></Field>
            <Field label="Recipient"><select className="select" value={s.assignee} onChange={e => update(i, { assignee: e.target.value })}>
              <option value="lawyer">Practice</option><option value="client">Client</option>
            </select></Field>
            <Field label="Task type"><select className="select" value={s.kind} onChange={e => update(i, { kind: e.target.value })}>
              {['other','document','filing','payment','callback'].map(k => <option key={k} value={k}>{k[0].toUpperCase()+k.slice(1)}</option>)}
            </select></Field>
          </div>
          <div className="row between wrap small">
            <span>{anchor && Math.abs(Number(s.days)) <= 730 && display(due(anchor, s))}</span>
            <label className="check"><input type="checkbox" checked={s.priority === 'high'} onChange={e => update(i, { priority: e.target.checked ? 'high' : 'normal' })} />High priority</label>
          </div>
        </div>)}
        <div className="row between wrap">
          <button className="btn" disabled={steps.length >= 15} onClick={() => setSteps([...steps, step()])}><Plus />Add step</button>
          <button className="btn btn-primary" disabled={!valid || !id || !anchor || name.trim().length < 2} onClick={() => setPreview(true)}>Preview tasks</button>
        </div>
      </div>
    </section>
    <aside className="card card-pad col gap-12"><h3>Run history</h3>
      {id ? <RunHistory caseId={id} contractId={contract?.id} refresh={refresh} /> : <p className="small muted">Choose a case to see its workflow history.</p>}
    </aside>
    {preview && <Modal title={name} onClose={busy ? undefined : () => setPreview(false)}
      footer={<button className="btn btn-primary" disabled={busy} onClick={run}>{clients ? 'Create tasks and notify client' : 'Create practice tasks'}</button>}>
      <p className="notice small">{clients ? `The client will see ${clients} request(s) immediately. Reminders follow your assistant settings.` : 'These tasks are private to your practice.'}</p>
      {steps.map((s, i) => <div key={i}><b>{s.title}</b>
        <p className="small muted">{s.assignee === 'client' ? 'Client' : team.data?.find(m => m.id === owner)?.name || 'Practice'} · {display(due(anchor, s))} · 5 PM IST
          {new Date(fromInputs(due(anchor, s), '17:00')) < new Date() && ' · Already overdue'}</p></div>)}
    </Modal>}
  </div>
}
