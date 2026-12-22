import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bot, CheckCircle2, Circle, FileUp, ListChecks, Pencil, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { addDays, fmtDateTime, fromInputs, toInputs } from '../lib/format'
import { useApi, useDebounced } from '../lib/hooks'
import { Confirm, Empty, ErrorState, Field, Modal, Segmented, useToast } from './ui'
import SubmissionReview from './SubmissionReview'
import '../styles/tasks.css'

const TYPES = { document: 'Document', filing: 'Filing', payment: 'Payment', callback: 'Call back', other: 'Other' }

export function TaskModal({ caseId, caseTitle, hearing, task, initial, onClose, onSaved }) {
  const toast = useToast()
  const chooseCase = !task && !caseId
  const [lookup, setLookup] = useState('')
  const term = useDebounced(lookup.trim())
  const cases = useApi(chooseCase ? '/tasks/cases' : null, { body: { q: term } })
  const [busy, setBusy] = useState(false)
  const [f, setForm] = useState(() => ({
    caseId: caseId || task?.case_id || '', hearing_id: task?.hearing_id || hearing?.id || '',
    owner_id: task?.owner_id || '', expected_type: '',
    assignee: task?.assignee || 'lawyer',
    kind: task?.kind || 'other',
    title: task?.title || '', description: task?.description || '', priority: task?.priority || 'normal',
    ...(task?.due_at ? toInputs(task.due_at) : { date: '', time: '18:00' }),
    ...initial,
  }))
  const set = (patch) => setForm((prev) => ({ ...prev, ...patch }))
  const shared = f.assignee === 'client'
  const members = useApi(!shared ? '/team' : null)
  const types = useApi(shared && f.kind === 'document' && !task ? '/tasks/document-types' : null)
  const choices = useApi(f.caseId ? `/cases/${f.caseId}/task-hearings` : null)
  const hearings = choices.data?.filter(h => h.case_id === f.caseId) || []
  const linked = hearings.find(h => h.id === f.hearing_id)
  const hearingAt = linked?.starts_at || hearings.find(h => new Date(h.starts_at) > new Date())?.starts_at
  const invalidLink = f.hearing_id && (!linked || (linked.id === hearing?.id && hearing.revision !== linked.revision))
  const due = f.date && f.time ? fromInputs(f.date, f.time) : null
  const canSave = !invalidLink && f.title.trim().length >= 2 && (!f.date || due) && (!shared || f.caseId || task)
  const save = async (event) => {
    event.preventDefault()
    if (busy || !canSave) return
    setBusy(true)
    try {
      const path = task ? `/tasks/${task.id}` : f.caseId ? `/cases/${f.caseId}/tasks` : '/tasks'
      const body = { title: f.title.trim(), description: f.description.trim(), priority: f.priority, due_at: due }
      if (f.hearing_id || task?.hearing_id) body.hearing_id = f.hearing_id || null
      if (linked) body.hearing_revision = linked.revision
      if (task) body.expected_revision = task.revision
      if (!shared) body.owner_id = f.owner_id || null
      if (!task && !shared && initial?.source_document_id) body.source_document_id = initial.source_document_id
      if (!task && shared && f.kind === 'document' && f.expected_type) body.expected_type = f.expected_type
      if (!task) Object.assign(body, { assignee: f.assignee, kind: f.kind })
      else {
        // Keep exact instants and concurrent edits to fields the user did not change.
        if (task.due_at && due && toInputs(task.due_at).date === f.date && toInputs(task.due_at).time === f.time) delete body.due_at
        for (const key of Object.keys(body)) if (key !== 'hearing_id' && body[key] === task[key]) delete body[key]
      }
      await api(path, { method: task ? 'PATCH' : 'POST', body })
      toast(task ? 'Task updated' : shared ? 'Request sent to your client' : 'Practice task added')
      onSaved()
      onClose()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <Modal title={task ? 'Edit task' : 'Add a task'} onClose={busy ? undefined : onClose}
      footer={<><button className="btn" disabled={busy} onClick={onClose}>Cancel</button>
        <button form="task-form" type="submit" className="btn btn-primary" disabled={busy || !canSave}>
          {busy && <span className="spinner" />}{task ? 'Save changes' : shared ? 'Send request' : 'Add task'}
        </button></>}>
      <form id="task-form" className="col gap-12" onSubmit={save}>
        {chooseCase && (lookup || term || cases.data?.has_more) && (
          <Field label="Find a case" hint="Showing up to 30 matches. Search by client, case title, case number or CNR.">
            <input className="input" type="search" value={lookup} maxLength={100}
              onChange={(e) => { setLookup(e.target.value); set({ caseId: '', hearing_id: '' }) }} />
          </Field>
        )}
        {chooseCase ? (
          <Field label="Case">
            <select className="select" disabled={cases.loading || term !== lookup.trim()} value={f.caseId} onChange={(e) => set({ caseId: e.target.value, hearing_id: '' })}>
              <option value="">{cases.loading ? 'Loading cases…' : shared ? 'Choose a case' : 'General practice task'}</option>
              {cases.data?.items.map((c) => <option key={c.id} value={c.id}>{c.title} · {c.case_number || c.client_name}</option>)}
            </select>
          </Field>
        ) : <b className="small">{caseTitle || task?.case_title || 'General task'}</b>}
        {chooseCase && cases.error && <ErrorState error={cases.error} onRetry={cases.reload} />}
        {!task && !initial?.source_document_id && !initial?.privateOnly && <Segmented value={f.assignee} onChange={(assignee) => set({ assignee, kind: assignee === 'client' ? 'document' : 'other' })}
          options={[{ value: 'lawyer', label: 'Practice' }, { value: 'client', label: 'Client' }]} />}
        <p className="small muted">{shared ? 'Your client will see this task and receive a notification.' : 'Only members of your practice can see this task.'}</p>
        {!shared && <Field label="Responsible member"><select className="select" value={f.owner_id} onChange={e => set({ owner_id: e.target.value })}>
          <option value="">Unassigned</option>
          {members.data?.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select></Field>}
        {!task && shared && f.kind === 'document' && <Field label="File review" hint="Choose a type to compare the upload and require practice approval.">
          <select className="select" value={f.expected_type} onChange={e => set({ expected_type: e.target.value })}>
            <option value="">Complete on upload</option>
            {Object.entries(types.data || {}).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </Field>}
        <Field label={shared ? 'What do you need from the client?' : 'Task title'}>
          <input className="input" required maxLength={200} placeholder={shared ? 'e.g. Copy of the rental agreement' : 'e.g. Review the hearing bundle'} value={f.title} onChange={(e) => set({ title: e.target.value })} />
        </Field>
        <Field label="Details (optional)"><textarea className="textarea" rows={2} maxLength={4000} value={f.description} onChange={(e) => set({ description: e.target.value })} /></Field>
        <div className="task-fields">
          {!task && <Field label="Type"><select className="select" value={f.kind} onChange={(e) => set({ kind: e.target.value })}>{Object.entries(TYPES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>}
          <Field label="Priority"><select className="select" value={f.priority} onChange={(e) => set({ priority: e.target.value })}><option value="normal">Normal</option><option value="high">High</option></select></Field>
        </div>
        {f.caseId && (hearings.length > 0 || f.hearing_id) && <Field label="Prepare for" hint={linked ? 'You can review this deadline when the hearing moves.' : 'Case-wide tasks appear at every hearing.'}>
          <select className="select" value={f.hearing_id} disabled={choices.loading} onChange={e => set({ hearing_id: e.target.value })}>
            <option value="">Whole case</option>
            {hearings.map(h => <option key={h.id} value={h.id}>{fmtDateTime(h.starts_at)} · {h.purpose}</option>)}
          </select>
        </Field>}
        {f.caseId && choices.error && <ErrorState error={choices.error} onRetry={choices.reload} />}
        {invalidLink && !choices.loading && <p className="task-alert small" role="alert">This hearing changed. Close and reopen the task to check the new date.</p>}
        <div className="task-fields">
          <Field label="Due date"><input className="input" type="date" value={f.date} onChange={(e) => set({ date: e.target.value })} /></Field>
          <Field label="Due time (IST)"><input className="input" type="time" value={f.time} disabled={!f.date} required={!!f.date} onChange={(e) => set({ time: e.target.value })} /></Field>
        </div>
        {hearingAt && <div className="row between wrap small">
          <span>Hearing · {fmtDateTime(hearingAt)} IST</span>
          {new Date(hearingAt) > addDays(new Date(), 1) && <button type="button" className="btn btn-sm" onClick={() => set(toInputs(addDays(hearingAt, -1)))}>Set 24 hours before</button>}
        </div>}
        {due && new Date(due) < new Date() && <p className="task-alert small" role="status">This deadline has already passed.</p>}
        {due && hearingAt && new Date(due) >= new Date(hearingAt) && <p className="task-alert small" role="status">This task will be due at or after the hearing starts.</p>}
      </form>
    </Modal>
  )
}

function TaskRow({ task: t, owner, isLawyer, showCase, onChanged, onEdit, onCancel }) {
  const toast = useToast()
  const fileInput = useRef(null)
  const [busy, setBusy] = useState(false)
  const done = t.status === 'done'
  const [review, setReview] = useState(false)
  const pending = !!t.expected_type && !!t.document_id && !done
  const upload = !isLawyer && !done && !pending && t.kind === 'document'
  const base = isLawyer ? '/lawyer' : '/client'
  const change = async (file) => {
    if (busy) return
    setBusy(true)
    try {
      if (file) {
        const form = new FormData()
        form.append('file', file)
        if (t.case_id) form.append('case_id', t.case_id)
        form.append('task_id', t.id)
        await api('/documents', { method: 'POST', form })
        toast(t.expected_type ? 'File sent for review' : 'Document uploaded and task completed')
      } else {
        await api(`/tasks/${t.id}`, { method: 'PATCH', body: { expected_revision: t.revision, status: done ? 'open' : 'done' } })
        toast(done ? 'Task reopened' : 'Task completed')
      }
      onChanged()
    } catch (err) { toast(err.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <li className={`task-row${done ? ' is-done' : ''}`}>
      <button className="btn btn-ghost btn-icon" disabled={busy || (t.expected_type && (!isLawyer || !done))} onClick={() => change()}
        aria-label={`${done ? 'Reopen' : 'Complete'} ${t.title}`}>
        {busy ? <span className="spinner" /> : done ? <CheckCircle2 /> : <Circle />}
      </button>
      <div className="task-content">
        <div className="row wrap gap-4">
          <b className="task-title">{t.title}</b>
          {t.priority === 'high' && <span className="badge badge-soft">High</span>}
          {t.created_by_assistant && <span className="badge"><Bot />Assistant</span>}
        </div>
        {showCase && t.case_id && <Link className="task-link" to={`${base}/cases/${t.case_id}?tab=tasks`}>{t.case_title}{t.case_number && ` · ${t.case_number}`}</Link>}
        {t.description && <p className="task-detail small prewrap">{t.description}</p>}
        <div className="task-meta">
          <span>{TYPES[t.kind]}</span>
          {isLawyer && <span>{t.assignee === 'client' ? t.client_name || 'Client' : owner || 'Practice'}</span>}
          {t.hearing_at && <span>Hearing · {fmtDateTime(t.hearing_at)} IST</span>}
          {pending && <span>{isLawyer ? 'Awaiting review' : 'File received · waiting for your lawyer'}</span>}
          {pending && isLawyer && <button className="btn btn-sm" onClick={() => setReview(true)}>Review file</button>}
          {isLawyer && t.assignee === 'lawyer' && t.document_id && <button className="btn btn-sm" onClick={() => setReview(true)}>View source</button>}
          {review && isLawyer && t.document_id && <SubmissionReview task={t} onChanged={onChanged} onClose={() => setReview(false)} />}
          {showCase && !t.case_id && <span>General{isLawyer && t.assignee === 'lawyer' && t.client_name ? ` · ${t.client_name}` : ''}</span>}
        </div>
      </div>
      <div className="task-deadline">
        {pending ? <span className="badge">In review</span> : <span className={t.overdue ? 'task-alert' : 'muted'}>{done ? 'Completed' : t.overdue ? 'Overdue' : t.due_at ? 'Due' : 'No due date'}</span>}
        {!pending && (done ? t.completed_at : t.due_at) && <time dateTime={done ? t.completed_at : t.due_at}>{fmtDateTime(done ? t.completed_at : t.due_at)} IST</time>}
      </div>
      {!done && (isLawyer || upload) && <div className="row gap-4 task-actions">
        {isLawyer && <>
          <button className="btn btn-ghost btn-icon" disabled={busy} aria-label={`Edit ${t.title}`} title="Edit task" onClick={() => onEdit(t)}><Pencil /></button>
          <button className="btn btn-ghost btn-icon" disabled={busy} aria-label={`Cancel ${t.title}`} title="Cancel task" onClick={() => onCancel(t)}><Trash2 /></button>
        </>}
        {upload && <>
          <button className="btn btn-sm" disabled={busy} onClick={() => fileInput.current?.click()}><FileUp />Upload</button>
          <input type="file" hidden ref={fileInput} accept=".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff,.docx,.txt" onChange={(e) => {
            const file = e.target.files[0]
            e.target.value = ''
            if (file) change(file)
          }} />
        </>}
      </div>}
    </li>
  )
}

export function TaskList({ tasks, isLawyer, caseTitle, showCase = false, onChanged }) {
  const team = useApi(isLawyer && tasks.some(t => t.owner_id) ? '/team' : null)
  const [edit, setEdit] = useState(null)
  const [cancel, setCancel] = useState(null)
  const toast = useToast()
  const remove = async () => {
    try {
      await api(`/tasks/${cancel.id}`, { method: 'PATCH', body: { expected_revision: cancel.revision, status: 'cancelled' } })
      toast('Task cancelled')
      setCancel(null)
      onChanged()
    } catch (err) { toast(err.message, { error: true }) }
  }
  if (!tasks.length) return <Empty icon={ListChecks} title="Nothing to do">{isLawyer ? 'Request documents or add a practice task.' : 'Your lawyer will add anything they need from you here.'}</Empty>
  return (
    <>
      <ul className="task-list">
        {tasks.map((t) => <TaskRow key={t.id} task={t} owner={team.data?.find(m => m.id === t.owner_id)?.name} isLawyer={isLawyer} showCase={showCase} onChanged={onChanged} onEdit={setEdit} onCancel={setCancel} />)}
      </ul>
      {edit && <TaskModal task={edit} caseTitle={caseTitle} onClose={() => setEdit(null)} onSaved={onChanged} />}
      {cancel && <Confirm danger title="Cancel this task?" message={`“${cancel.title}” will leave the task list and its pending reminders will stop.`}
        confirmLabel="Cancel task" onConfirm={remove} onClose={() => setCancel(null)} />}
    </>
  )
}
