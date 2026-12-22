import { useState } from 'react'
import { ArrowLeft, ArrowRight, CalendarClock, Gavel, ListPlus, Pencil, ShieldCheck } from 'lucide-react'
import { api } from '../lib/api'
import { fmtDate, fmtDateTime, fmtTime, fromInputs, plural, toInputs } from '../lib/format'
import { TaskList, TaskModal } from './TaskTools'
import { DictateButton } from './Voice'
import { Empty, Field, Modal, Segmented, useToast } from './ui'
import '../styles/hearings.css'

const outcomes = [
  { value: 'scheduled', label: 'Scheduled' }, { value: 'completed', label: 'Heard' },
  { value: 'adjourned', label: 'Adjourned' }, { value: 'cancelled', label: 'Cancelled' },
]

function DateFields({ date, time, onChange }) {
  return <div className="hearing-fields">
    <Field label="Date"><input className="input" type="date" value={date} onChange={e => onChange({ date: e.target.value })} /></Field>
    <Field label="Time (IST)"><input className="input" type="time" value={time} onChange={e => onChange({ time: e.target.value })} /></Field>
  </div>
}

// A suggestion is only a time interval. The user must opt in for each task.
function candidate(task, original, target) {
  if (!task.due_at || !target || task.awaiting_review) return null
  const lead = Date.parse(original) - Date.parse(task.due_at)
  const date = new Date(Date.parse(target) - lead)
  return lead > 0 && date.getTime() > Date.now() ? toInputs(date) : null
}

function DeadlineReview({ hearing, tasks, body, busy, onBack, onClose, onSave }) {
  const [edits, setEdits] = useState({})
  const target = body.starts_at || body.next_date
  const changed = Object.keys(edits).length
  const ending = body.status !== 'scheduled'
  const rows = tasks.map(t => {
    const edit = edits[t.id]
    const due = edit?.date && edit?.time ? fromInputs(edit.date, edit.time) : null
    const invalid = !!edit && !(Date.parse(due) > Date.now() && Date.parse(due) < Date.parse(target))
    return { t, edit, due, invalid, suggestion: candidate(t, hearing.starts_at, target) }
  })
  const save = () => onSave({ ...body, task_review: rows.map(({ t, due }) => ({
    id: t.id, revision: t.revision, ...(due && { due_at: due }),
  })) })
  const set = (id, value) => setEdits(prev => {
    const next = { ...prev }
    if (value) next[id] = value
    else delete next[id]
    return next
  })
  const clientChanges = rows.filter(r => r.edit && r.t.assignee === 'client').length
  return <Modal wide title="Review preparation" onClose={busy ? undefined : onClose} footer={<>
    <button className="btn" disabled={busy} onClick={onBack}><ArrowLeft />Back</button>
    <button className="btn btn-primary" disabled={busy || changed > 100 || rows.some(r => r.invalid)} onClick={save}>
      {busy && <span className="spinner" />}Save hearing{changed ? ' and ' + plural(changed, 'deadline') : ''}
    </button>
  </>}>
    <div className="hearing-shift">
      <div><span>Original hearing · IST</span><b>{fmtDateTime(hearing.starts_at)}</b></div>
      <ArrowRight aria-hidden="true" />
      <div><span>{ending ? 'Next hearing' : 'New time'} · IST</span><b>{target ? fmtDateTime(target) : 'No date set'}</b></div>
    </div>
    <div className="col gap-4">
      <b>{plural(tasks.length, 'open task')}</b>
      <p className="small muted">{ending && (target ? 'Open tasks will follow the next hearing. ' : 'Open tasks will return to the whole case. ')}
        {target ? 'Dates stay fixed unless you change them. Suggestions preserve preparation time. Verify each deadline against the order.' : 'All deadlines stay fixed.'}</p>
    </div>
    <ul className="deadline-list">
      {rows.map(({ t, edit, due, invalid, suggestion }) => (
        <li key={t.id} className={edit ? 'changing' : ''}>
          <div className="deadline-choice">
            <div>
              <span className="deadline-owner">{t.assignee === 'client' ? 'Client request' : 'Private to practice'}</span>
              <b>{t.title}</b>
              {t.awaiting_review ? <span className="small muted">File submitted · awaiting practice review</span> : <>
                <span className="small">{t.due_at ? fmtDateTime(t.due_at) + ' IST' : 'No deadline'}</span>
                {t.overdue ? <span className="task-alert small">Original deadline has passed</span>
                  : target && Date.parse(t.due_at) >= Date.parse(target) && <span className="task-alert small">Due at or after the new hearing</span>}
              </>}
            </div>
            {target && !t.awaiting_review && <label className="check small">
              <input type="checkbox" aria-label={'Change deadline for ' + t.title} checked={!!edit}
                onChange={e => set(t.id, e.target.checked ? suggestion || { date: '', time: '' } : null)} />
              <span>{edit ? 'Change deadline' : suggestion ? 'Move to ' + fmtDateTime(fromInputs(suggestion.date, suggestion.time)) : 'Choose new deadline'}</span>
            </label>}
          </div>
          {edit && <>
            <DateFields {...edit} onChange={patch => set(t.id, { ...edit, ...patch })} />
            {invalid && <p role="alert" className="task-alert small">Choose a future time before the hearing.</p>}
            {!invalid && due && <p className="small">New deadline · {fmtDateTime(due)} IST</p>}
          </>}
        </li>
      ))}
    </ul>
    <div className="notice" role="status"><ShieldCheck /><span>{changed > 100 ? 'Change up to 100 deadlines at once.' :
      `${plural(changed, 'deadline')} changing · ${tasks.length - changed} unchanged. ` +
      (clientChanges ? `Your client will receive ${plural(clientChanges, 'deadline update')}.` : 'No client deadlines will change.')}</span></div>
  </Modal>
}

export function HearingModal({ caseId, hearing, tasks = [], suggestion, onClose, onSaved }) {
  const toast = useToast()
  const init = hearing ? toInputs(hearing.starts_at)
    : suggestion ? { date: suggestion.date, time: '' }
    : { date: toInputs(new Date(Date.now() + 7 * 86400000)).date, time: '10:30' }
  const [f, setF] = useState({
    ...init, purpose: hearing?.purpose || '', court_hall: hearing?.court_hall || '',
    court_name: hearing?.court_name || '', judge: hearing?.judge || '', client_must_attend: hearing?.client_must_attend ?? true,
    status: hearing?.status || 'scheduled', outcome_notes: hearing?.outcome_notes || '',
  })
  const [next, setNext] = useState({ date: '', time: '', purpose: '' })
  const [review, setReview] = useState(false)
  const [conflict, setConflict] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = patch => setF(prev => ({ ...prev, ...patch }))
  const scheduled = f.status === 'scheduled'
  const canContinue = ['completed', 'adjourned'].includes(f.status)
  const missingTime = scheduled ? !f.date || !f.time : canContinue && (!!next.date !== !!next.time)
  const invalidNext = canContinue && next.date && next.time && Date.parse(fromInputs(next.date, next.time)) <= Date.parse(hearing.starts_at)
  const changed = f.date !== init.date || f.time !== init.time
  const affected = hearing?.status === 'scheduled' && (!scheduled || changed)
  const check = affected && tasks.length > 0
  const body = {
    purpose: f.purpose, court_hall: f.court_hall || null, court_name: f.court_name || null,
    judge: f.judge || null, client_must_attend: f.client_must_attend,
  }
  if (hearing) {
    Object.assign(body, { expected_revision: hearing.revision, status: f.status, outcome_notes: f.outcome_notes || null })
    if (canContinue && next.date) Object.assign(body, { next_date: fromInputs(next.date, next.time), next_purpose: next.purpose || null })
    if (affected) body.task_review = []
  }
  if (scheduled && (!hearing || changed)) body.starts_at = fromInputs(f.date, f.time)
  const save = async payload => {
    if (busy || conflict || missingTime || invalidNext) return
    setBusy(true)
    try {
      if (hearing) await api(`/hearings/${hearing.id}`, { method: 'PATCH', body: payload })
      else await api(`/cases/${caseId}/hearings`, { method: 'POST', body: payload })
      toast(hearing ? 'Hearing updated' : 'Hearing added to the calendar')
      onSaved()
      onClose()
    } catch (e) {
      if (e.code === 'stale_review') { onSaved(); setReview(false); setConflict(true) }
      toast(e.message, { error: true, ms: 6500 })
    } finally { setBusy(false) }
  }
  if (review) return <DeadlineReview hearing={hearing} tasks={tasks} body={body} busy={busy}
    onBack={() => setReview(false)} onClose={onClose} onSave={save} />
  return (
    <Modal title={hearing ? 'Update hearing' : suggestion ? 'Review hearing date' : 'Add a hearing'}
      onClose={busy ? undefined : onClose} footer={<>
        <button className="btn" disabled={busy} onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" disabled={conflict || busy || !!missingTime || !!invalidNext} onClick={() => check ? setReview(true) : save(body)}>
          {busy && <span className="spinner" />}{check ? 'Review preparation' : 'Save'}
        </button>
      </>}>
      {conflict && <div className="notice" role="alert">No changes saved. This hearing or its tasks changed while you worked. Copy any notes you want to keep, then close and reopen the hearing to review the latest version.</div>}
      {suggestion && <div className="notice col">
        <span>Check the extracted date against the original and enter the hearing time in IST. Saving will notify the client.</span>
        <a className="link" href={suggestion.doc.url} target="_blank" rel="noreferrer">Open {suggestion.doc.name}</a>
      </div>}
      {hearing && <div className="hearing-status">
        <span className="small muted">What happened?</span>
        <Segmented value={f.status} onChange={status => set({ status })} options={outcomes} />
      </div>}
      {scheduled && <DateFields date={f.date} time={f.time} onChange={set} />}
      <Field label="Purpose"><input className="input" maxLength={200} placeholder="e.g. Evidence of complainant, Arguments, Counter filing" value={f.purpose} onChange={e => set({ purpose: e.target.value })} /></Field>
      <div className="grid-2">
        <Field label="Court hall"><input className="input" maxLength={60} value={f.court_hall} onChange={e => set({ court_hall: e.target.value })} /></Field>
        <Field label="Judge (optional)"><input className="input" maxLength={120} value={f.judge} onChange={e => set({ judge: e.target.value })} /></Field>
      </div>
      <Field label="Court (if different from the case)"><input className="input" maxLength={200} value={f.court_name} onChange={e => set({ court_name: e.target.value })} /></Field>
      <label className="check"><input type="checkbox" checked={f.client_must_attend} onChange={e => set({ client_must_attend: e.target.checked })} />Client must attend</label>
      {hearing && !scheduled && <>
        <Field label="Notes on what happened" hint="Shared with your client in the case timeline.">
          <div className="row-top"><textarea className="textarea" maxLength={4000} value={f.outcome_notes} onChange={e => set({ outcome_notes: e.target.value })} /><DictateButton onText={t => set({ outcome_notes: `${f.outcome_notes} ${t}`.trim() })} /></div>
        </Field>
        {canContinue && <div className="card card-pad col gap-12">
          <b className="small">Next date of hearing</b>
          <DateFields {...next} onChange={patch => setNext({ ...next, ...patch })} />
          {invalidNext && <p className="task-alert small" role="alert">The next hearing must start after the original hearing.</p>}
          <Field label="Listed for"><input className="input" maxLength={200} value={next.purpose} onChange={e => setNext({ ...next, purpose: e.target.value })} /></Field>
        </div>}
      </>}
      {affected && <div className="notice"><CalendarClock /><span>{check
        ? `Review ${plural(tasks.length, 'linked task')} before saving. All other deadlines stay fixed.`
        : 'No open tasks are linked to this hearing. Case deadlines stay fixed.'}</span></div>}
    </Modal>
  )
}

export default function Hearings({ c, isLawyer, onChanged }) {
  const [edit, setEdit] = useState(null)
  const [adding, setAdding] = useState(null)
  const [expanded, setExpanded] = useState(null)
  if (!c.hearings.length) return <Empty icon={Gavel} title="No hearings yet">{isLawyer ? 'Add the next date to remind your client automatically.' : 'Hearing dates will show here.'}</Empty>
  const groups = new Map()
  for (const task of c.tasks) {
    if (task.status !== 'open' || !task.hearing_id) continue
    if (!groups.has(task.hearing_id)) groups.set(task.hearing_id, [])
    groups.get(task.hearing_id).push(task)
  }
  const now = Date.now()
  const upcoming = h => h.status === 'scheduled' && Date.parse(h.starts_at) >= now
  const ordered = [...c.hearings.filter(upcoming).reverse(), ...c.hearings.filter(h => !upcoming(h))]
  return <>
    {ordered.map((h, i) => {
      const linked = groups.get(h.id) || []
      const [day, month, year] = fmtDate(h.starts_at, { weekday: false, year: true }).split(' ')
      const first = i === 0 && upcoming(h)
      const scheduled = h.status === 'scheduled'
      const label = scheduled && !upcoming(h) ? 'Awaiting outcome' : outcomes.find(o => o.value === h.status)?.label
      return <article key={h.id} className="hearing-entry">
        <div className="hearing-row">
          <time dateTime={h.starts_at} className={'hearing-date' + (first ? ' next' : '')}>
            <span>{month}</span><b>{day}</b><span>{year}</span>
          </time>
          <div className="hearing-details">
            <div className="row wrap"><b>{h.purpose || 'Hearing'}</b><span className="badge badge-soft">{first ? 'Next hearing' : label}</span></div>
            <p className="small">{[fmtTime(h.starts_at) + ' IST', h.court_name || c.court_name, h.court_hall && 'Hall ' + h.court_hall, h.judge].filter(Boolean).join(' · ')}</p>
            {scheduled && <p className="small muted">{h.client_must_attend ? isLawyer ? 'Client must attend' : 'You must attend' : 'Client attendance optional'}</p>}
            {h.outcome_notes && <p className="prewrap small">{h.outcome_notes}</p>}
          </div>
          <div className="hearing-actions row wrap">
            {linked.length > 0 && <button className="btn btn-sm" aria-expanded={expanded === h.id}
              onClick={() => setExpanded(expanded === h.id ? null : h.id)}>{plural(linked.length, 'linked task')}</button>}
            {isLawyer && scheduled && <button className="btn btn-sm" onClick={() => setAdding(h)}><ListPlus />Add task</button>}
            {isLawyer && <button className="btn btn-sm btn-ghost" aria-label={'Update ' + h.purpose + ' on ' + fmtDateTime(h.starts_at)}
              onClick={() => setEdit({ hearing: h, tasks: linked })}><Pencil />Update</button>}
          </div>
        </div>
        {expanded === h.id && linked.length > 0 && <TaskList tasks={linked} caseTitle={c.title} isLawyer={isLawyer} onChanged={onChanged} />}
      </article>
    })}
    {edit && <HearingModal caseId={c.id} {...edit} onClose={() => setEdit(null)} onSaved={onChanged} />}
    {adding && <TaskModal caseId={c.id} caseTitle={c.title} hearing={adding} onClose={() => setAdding(null)} onSaved={onChanged} />}
  </>
}
