import { lazy, Suspense, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft, Bot, Brain, Check, Clock, Gavel, ListChecks, MessageSquare, NotebookPen,
  Plus, RefreshCw, Search, Sparkles, Trash2,
} from 'lucide-react'
import { AskInput, AskThread, useAsk } from '../../components/AIChatBar'
import { DocumentList, UploadZone } from '../../components/Documents'
import CourtRecords from '../../components/CourtRecords'
import { TaskList, TaskModal } from '../../components/TaskTools'
import { DictateButton, ListenButton } from '../../components/Voice'
import { Confirm, Empty, ErrorState, Field, Modal, PageLoader, ProgressBar, Segmented, Tabs, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { dayKey, fmtDate, fmtDateTime, fromInputs, timeAgo, toInputs, untilText } from '../../lib/format'
import { useApi, useCatalog } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const Billing = lazy(() => import('./Billing'))
const Evidence = lazy(() => import('../lawyer/Evidence'))

/* ---------------------------------------------------------------- forms */
function HearingModal({ caseId, hearing, suggestion, onClose, onSaved }) {
  const toast = useToast()
  const editing = !!hearing
  const init = hearing ? toInputs(hearing.starts_at)
    : suggestion ? { date: suggestion.date, time: '' }
    : { date: toInputs(new Date(Date.now() + 7 * 86400000)).date, time: '10:30' }
  const [f, setF] = useState({
    date: init.date, time: init.time, purpose: hearing?.purpose || '', court_hall: hearing?.court_hall || '',
    court_name: hearing?.court_name || '', judge: hearing?.judge || '', client_must_attend: hearing?.client_must_attend ?? true,
    status: hearing?.status || 'scheduled', outcome_notes: hearing?.outcome_notes || '', next_date: '', next_time: '10:30', next_purpose: '',
  })
  const [busy, setBusy] = useState(false)
  const set = (p) => setF((x) => ({ ...x, ...p }))
  const missingTime = (f.status === 'scheduled' && (!f.date || !f.time)) || (f.next_date && !f.next_time)
  const save = async () => {
    if (busy || missingTime) return
    setBusy(true)
    try {
      if (editing) {
        const body = { purpose: f.purpose, court_hall: f.court_hall || null, court_name: f.court_name || null, judge: f.judge || null, client_must_attend: f.client_must_attend, status: f.status, outcome_notes: f.outcome_notes || null }
        if (f.status === 'scheduled') body.starts_at = fromInputs(f.date, f.time)
        if (['completed', 'adjourned'].includes(f.status) && f.next_date) { body.next_date = fromInputs(f.next_date, f.next_time); body.next_purpose = f.next_purpose || null }
        await api(`/hearings/${hearing.id}`, { method: 'PATCH', body })
      } else {
        await api(`/cases/${caseId}/hearings`, { method: 'POST', body: { starts_at: fromInputs(f.date, f.time), purpose: f.purpose, court_hall: f.court_hall || null, court_name: f.court_name || null, judge: f.judge || null, client_must_attend: f.client_must_attend } })
      }
      toast(editing ? 'Hearing updated' : 'Hearing added to the calendar'); onSaved(); onClose()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <Modal title={editing ? 'Update hearing' : suggestion ? 'Review hearing date' : 'Add a hearing'} onClose={busy ? undefined : onClose} footer={<><button className="btn" disabled={busy} onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !!missingTime} onClick={save}>{busy && <span className="spinner" />}Save</button></>}>
      {suggestion && <div className="notice col">
        <span>Check the extracted date against the original and enter the hearing time in IST. Saving will notify the client.</span>
        <a className="link" href={suggestion.doc.url} target="_blank" rel="noreferrer">Open {suggestion.doc.name}</a>
      </div>}
      {editing && (
        <Field label="What happened?">
          <Segmented value={f.status} onChange={(status) => set({ status })} options={[{ value: 'scheduled', label: 'Scheduled' }, { value: 'completed', label: 'Heard' }, { value: 'adjourned', label: 'Adjourned' }, { value: 'cancelled', label: 'Cancelled' }]} />
        </Field>
      )}
      {(!editing || f.status === 'scheduled') && (
        <div className="grid-2">
          <Field label="Date"><input className="input" type="date" value={f.date} onChange={(e) => set({ date: e.target.value })} /></Field>
          <Field label="Time (IST)"><input className="input" type="time" value={f.time} onChange={(e) => set({ time: e.target.value })} /></Field>
        </div>
      )}
      <Field label="Purpose"><input className="input" placeholder="e.g. Evidence of complainant, Arguments, Counter filing" value={f.purpose} onChange={(e) => set({ purpose: e.target.value })} /></Field>
      <div className="grid-2">
        <Field label="Court hall"><input className="input" value={f.court_hall} onChange={(e) => set({ court_hall: e.target.value })} /></Field>
        <Field label="Judge (optional)"><input className="input" value={f.judge} onChange={(e) => set({ judge: e.target.value })} /></Field>
      </div>
      <Field label="Court (if different from the case)"><input className="input" value={f.court_name} onChange={(e) => set({ court_name: e.target.value })} /></Field>
      <label className="check"><input type="checkbox" checked={f.client_must_attend} onChange={(e) => set({ client_must_attend: e.target.checked })} />Client must attend</label>
      {editing && f.status !== 'scheduled' && (
        <>
          <Field label="Notes on what happened" hint="Shared with your client in the case timeline.">
            <div className="row-top"><textarea className="textarea" value={f.outcome_notes} onChange={(e) => set({ outcome_notes: e.target.value })} /><DictateButton onText={(t) => set({ outcome_notes: `${f.outcome_notes} ${t}`.trim() })} /></div>
          </Field>
          {['completed', 'adjourned'].includes(f.status) && (
            <div className="card card-pad col gap-12" style={{ background: 'var(--bg-soft)' }}>
              <b className="small">Next date of hearing</b>
              <div className="grid-2">
                <Field label="Date"><input className="input" type="date" value={f.next_date} onChange={(e) => set({ next_date: e.target.value })} /></Field>
                <Field label="Time (IST)"><input className="input" type="time" value={f.next_time} onChange={(e) => set({ next_time: e.target.value })} /></Field>
              </div>
              <Field label="Listed for"><input className="input" value={f.next_purpose} onChange={(e) => set({ next_purpose: e.target.value })} /></Field>
            </div>
          )}
        </>
      )}
    </Modal>
  )
}

function EditCaseModal({ c, onClose, onSaved }) {
  const toast = useToast()
  const catalog = useCatalog()
  const [f, setF] = useState({
    title: c.title, case_number: c.case_number || '', cnr_number: c.cnr_number || '', court_type: c.court_type || '', court_name: c.court_name || '',
    judge: c.judge || '', opposing_party: c.opposing_party || '', opposing_counsel: c.opposing_counsel || '', client_role: c.client_role || '',
    acts_sections: (c.acts_sections || []).join(', '), description: c.description || '', priority: c.priority, status: c.status, outcome: c.outcome || '',
  })
  const [busy, setBusy] = useState(false)
  const set = (p) => setF((x) => ({ ...x, ...p }))
  const save = async () => {
    setBusy(true)
    try {
      await api(`/cases/${c.id}`, { method: 'PATCH', body: { ...f, acts_sections: f.acts_sections.split(',').map((s) => s.trim()).filter(Boolean), cnr_number: f.cnr_number || null, court_type: f.court_type || null, client_role: f.client_role || null, outcome: f.outcome || null } })
      toast('Case updated'); onSaved(); onClose()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <Modal wide title="Edit case details" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy} onClick={save}>Save</button></>}>
      <Field label="Title"><input className="input" value={f.title} onChange={(e) => set({ title: e.target.value })} /></Field>
      <div className="grid-2">
        <Field label="Case number"><input className="input" value={f.case_number} onChange={(e) => set({ case_number: e.target.value })} /></Field>
        <Field label="CNR number" hint="16 characters, from eCourts"><input className="input mono" value={f.cnr_number} onChange={(e) => set({ cnr_number: e.target.value })} /></Field>
        <Field label="Court type"><select className="select" value={f.court_type} onChange={(e) => set({ court_type: e.target.value })}><option value="">-</option>{catalog?.court_types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}</select></Field>
        <Field label="Court"><input className="input" value={f.court_name} onChange={(e) => set({ court_name: e.target.value })} /></Field>
        <Field label="Judge"><input className="input" value={f.judge} onChange={(e) => set({ judge: e.target.value })} /></Field>
        <Field label="Client is the"><select className="select" value={f.client_role} onChange={(e) => set({ client_role: e.target.value })}><option value="">-</option>{catalog?.client_roles.map((r) => <option key={r}>{r}</option>)}</select></Field>
        <Field label="Opposite party"><input className="input" value={f.opposing_party} onChange={(e) => set({ opposing_party: e.target.value })} /></Field>
        <Field label="Opposing counsel"><input className="input" value={f.opposing_counsel} onChange={(e) => set({ opposing_counsel: e.target.value })} /></Field>
      </div>
      <Field label="Acts & sections" hint="Separate with commas, e.g. Section 138 NI Act, BNS 318"><input className="input" value={f.acts_sections} onChange={(e) => set({ acts_sections: e.target.value })} /></Field>
      <Field label="Background"><textarea className="textarea" rows={4} value={f.description} onChange={(e) => set({ description: e.target.value })} /></Field>
      <div className="grid-2">
        <Field label="Status"><select className="select" value={f.status} onChange={(e) => set({ status: e.target.value })}><option value="open">Open</option><option value="on_hold">On hold</option><option value="closed">Closed</option></select></Field>
        <Field label="Priority"><select className="select" value={f.priority} onChange={(e) => set({ priority: e.target.value })}><option value="normal">Normal</option><option value="high">High</option></select></Field>
      </div>
      {f.status === 'closed' && <Field label="Outcome"><textarea className="textarea" rows={3} value={f.outcome} onChange={(e) => set({ outcome: e.target.value })} /></Field>}
    </Modal>
  )
}

/* ---------------------------------------------------------------- sections */
function Stages({ c, isLawyer, onChanged }) {
  const toast = useToast()
  const [moving, setMoving] = useState(null)
  const [note, setNote] = useState('')
  const move = async () => {
    try { await api(`/cases/${c.id}`, { method: 'PATCH', body: { stage: moving.key, stage_note: note || null } }); toast(`Moved to ${moving.label}`); setMoving(null); setNote(''); onChanged() } catch (e) { toast(e.message, { error: true }) }
  }
  return (
    <div className="stages">
      {c.stages.map((s, i) => (
        <div key={s.key} className={`stage ${s.state}`}>
          <span className="knob">{s.state === 'done' ? <Check /> : i + 1}</span>
          <div>
            <div className="row between gap-8">
              <div className="s-title">{s.label}{s.state === 'current' && <span className="badge badge-solid" style={{ marginLeft: 8 }}>Now</span>}</div>
              {isLawyer && s.state !== 'current' && c.status !== 'closed' && <button className="btn btn-ghost btn-sm" onClick={() => setMoving(s)}>Move here</button>}
            </div>
            {(s.state === 'current' || !isLawyer) && <div className="s-desc">{s.description}</div>}
          </div>
        </div>
      ))}
      {moving && (
        <Modal title={`Move to “${moving.label}”`} onClose={() => setMoving(null)} footer={<><button className="btn" onClick={() => setMoving(null)}>Cancel</button><button className="btn btn-primary" onClick={move}>Move</button></>}>
          <p className="small muted">{moving.description}</p>
          <Field label="Note for your client (optional)" hint="Shared in the timeline and sent as a case update if enabled.">
            <div className="row-top"><textarea className="textarea" rows={3} value={note} onChange={(e) => setNote(e.target.value)} /><DictateButton onText={(t) => setNote((n) => `${n} ${t}`.trim())} /></div>
          </Field>
        </Modal>
      )}
    </div>
  )
}

function Hearings({ c, isLawyer, onChanged }) {
  const [edit, setEdit] = useState(null)
  if (!c.hearings.length) return <Empty icon={Gavel} title="No hearings yet">{isLawyer ? 'Add the next date to remind your client automatically.' : 'Hearing dates will show here.'}</Empty>
  return (
    <>
      <div className="list">
        {c.hearings.map((h) => (
          <div key={h.id} className={`list-item ${isLawyer ? 'clickable' : ''}`} onClick={() => isLawyer && setEdit(h)}>
            <div style={{ width: 54, textAlign: 'center' }}><div className="tiny muted">{fmtDate(h.starts_at, { weekday: false }).split(' ')[1]}</div><div style={{ fontSize: 22, fontWeight: 600 }}>{fmtDate(h.starts_at, { weekday: false }).split(' ')[0]}</div></div>
            <div className="grow">
              <b>{h.purpose}</b>
              <div className="small muted">{fmtDateTime(h.starts_at)}{h.court_hall ? ` · Hall ${h.court_hall}` : ''}{h.judge ? ` · ${h.judge}` : ''}</div>
              {h.outcome_notes && <div className="small mt-4">{h.outcome_notes}</div>}
            </div>
            <span className={`badge ${h.status === 'scheduled' ? '' : 'badge-soft'}`}>{h.status === 'scheduled' ? untilText(h.starts_at) : h.status === 'completed' ? 'Heard' : h.status.charAt(0).toUpperCase() + h.status.slice(1)}</span>
          </div>
        ))}
      </div>
      {edit && <HearingModal caseId={c.id} hearing={edit} onClose={() => setEdit(null)} onSaved={onChanged} />}
    </>
  )
}

function Notes({ c, isLawyer, onChanged }) {
  const toast = useToast()
  const [body, setBody] = useState('')
  const [visibility, setVisibility] = useState('internal')
  const [source, setSource] = useState('typed')
  const [del, setDel] = useState(null)
  const add = async () => {
    try { await api(`/cases/${c.id}/notes`, { method: 'POST', body: { body, visibility, source } }); setBody(''); setSource('typed'); onChanged() } catch (e) { toast(e.message, { error: true }) }
  }
  return (
    <div className="col gap-12">
      {isLawyer && (
        <div className="card card-pad col gap-8">
          <div className="row-top"><textarea className="textarea" rows={3} placeholder="Add a note - or dictate one after court" value={body} onChange={(e) => setBody(e.target.value)} />
            <DictateButton onText={(t) => { setBody((b) => `${b} ${t}`.trim()); setSource('voice') }} /></div>
          <div className="row between">
            <Segmented value={visibility} onChange={setVisibility} options={[{ value: 'internal', label: 'Private' }, { value: 'client', label: 'Share with client' }]} />
            <button className="btn btn-primary btn-sm" disabled={!body.trim()} onClick={add}><Plus />Add note</button>
          </div>
        </div>
      )}
      {!c.notes.length ? <Empty icon={NotebookPen} title="No notes yet" />
        : c.notes.map((n) => (
          <div key={n.id} className="card card-pad">
            <div className="row between"><span className="small muted">{n.author} · {timeAgo(n.created_at)}{n.source === 'voice' ? ' · dictated' : ''}</span>
              <div className="row">{isLawyer && <span className="badge">{n.visibility === 'client' ? 'Shared' : 'Private'}</span>}
                {isLawyer && <button className="btn btn-ghost btn-icon btn-sm" onClick={() => setDel(n)} aria-label="Delete note"><Trash2 /></button>}</div></div>
            <p className="prewrap mt-8">{n.body}</p>
          </div>
        ))}
      {del && <Confirm title="Delete note?" danger confirmLabel="Delete" message="This note will be removed." onClose={() => setDel(null)} onConfirm={async () => { await api(`/notes/${del.id}`, { method: 'DELETE' }); setDel(null); onChanged() }} />}
    </div>
  )
}

function Timeline({ caseId }) {
  const { data } = useApi(`/cases/${caseId}/timeline`, { query: { limit: 100 } })
  if (!data) return <span className="spinner" />
  if (!data.length) return <Empty icon={Clock} title="Nothing yet" />
  return (
    <div className="timeline">
      {data.map((e) => (
        <div key={e.id} className={`tl-item ${['stage_changed', 'case_opened', 'case_closed', 'hearing_scheduled'].includes(e.kind) ? 'strong' : ''}`}>
          <div className="row between"><b className="small">{e.title}</b><span className="tiny muted nowrap">{timeAgo(e.created_at)}</span></div>
          {e.detail && <p className="small muted mt-4">{e.detail}</p>}
          {e.actor_type === 'assistant' && <span className="tiny muted row gap-4 mt-4"><Bot size={12} />by the assistant</span>}
        </div>
      ))}
    </div>
  )
}

function MemorySearch({ caseId }) {
  const [q, setQ] = useState('')
  const [items, setItems] = useState(null)
  const [busy, setBusy] = useState(false)
  const search = async (e) => {
    e.preventDefault()
    if (q.trim().length < 2) return
    setBusy(true)
    try { setItems(await api(`/cases/${caseId}/memory`, { query: { q } })) } finally { setBusy(false) }
  }
  return (
    <div className="col gap-12">
      <form onSubmit={search} className="row"><div className="input-icon grow"><Search /><input className="input" placeholder="Search everything in this case - chats, notes, documents, calls" value={q} onChange={(e) => setQ(e.target.value)} /></div><button className="btn" disabled={busy}>{busy ? <span className="spinner" /> : 'Search'}</button></form>
      {items && (items.length === 0 ? <p className="muted small">Nothing found.</p> : (
        <div className="list card">
          {items.map((it) => <div key={it.id} className="card-body"><div className="row between"><b className="small">{it.title}</b><span className="badge badge-soft">{it.source_type}</span></div><p className="small muted mt-4 clamp-3">{it.content}</p></div>)}
        </div>
      ))}
    </div>
  )
}

function Brief({ c, isLawyer, onChanged }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const b = c.brief
  const refresh = async () => { setBusy(true); try { await api(`/cases/${c.id}/brief/refresh`, { method: 'POST' }); onChanged() } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) } }
  return (
    <div className="card">
      <div className="card-head">
        <div className="row"><Brain size={16} /><h3>{isLawyer ? 'Case brief' : 'Your case in brief'}</h3></div>
        <div className="row">
          {b && <ListenButton text={b.summary} />}
          {isLawyer && <button className="btn btn-ghost btn-sm" onClick={refresh} disabled={busy}>{busy ? <span className="spinner" /> : <RefreshCw />}Refresh</button>}
        </div>
      </div>
      <div className="card-body col gap-12">
        {!b ? <p className="small muted">A summary appears here once there is some activity on the case.</p> : (
          <>
            <p style={{ lineHeight: 1.65 }}>{b.summary}</p>
            {b.next_steps?.length > 0 && <div><div className="label mb-8">Next steps</div><ul style={{ margin: 0, paddingLeft: 18 }} className="small">{b.next_steps.map((s, i) => <li key={i}>{s}</li>)}</ul></div>}
            {isLawyer && b.risks?.length > 0 && <div><div className="label mb-8">Watch out for</div><ul style={{ margin: 0, paddingLeft: 18 }} className="small">{b.risks.map((s, i) => <li key={i}>{s}</li>)}</ul></div>}
            <span className="tiny subtle">Updated {timeAgo(b.updated_at)}</span>
          </>
        )}
      </div>
    </div>
  )
}

function CaseAssistant({ caseId, isLawyer, language }) {
  const { messages, busy, ask, stop } = useAsk({ caseId })
  return (
    <div className="inline-ai">
      <div className="card-head"><div className="row"><Sparkles size={16} /><h3>Ask about this case</h3></div></div>
      <div className="card-body col gap-12" style={{ maxHeight: 460, overflowY: 'auto' }}>
        <AskThread messages={messages} busy={busy} onPick={ask} language={language}
          suggestions={isLawyer ? ['List the open tasks for this case', 'Summarise the case so far', 'Prepare me for the next hearing', 'Draft an update for the client'] : ['What do I need to do now?', 'Explain where my case stands', 'What should I bring to the next hearing?', 'What happens after this stage?']} />
      </div>
      <div className="card-body" style={{ borderTop: '1px solid var(--line)' }}><AskInput onAsk={ask} busy={busy} onStop={stop} language={language} placeholder="Ask about this case…" /></div>
    </div>
  )
}

/* ---------------------------------------------------------------- page */
export default function CaseDetail() {
  const { caseId } = useParams()
  const { user, isLawyer } = useAuth()
  const { data: c, error, loading, reload } = useApi(`/cases/${caseId}`)
  const [params, setParams] = useSearchParams()
  const requestedTab = params.get('tab')
  const tab = ['hearings', 'tasks', 'documents', 'notes', 'timeline', 'billing', ...(isLawyer ? ['memory', 'evidence'] : [])].includes(requestedTab) ? requestedTab : 'overview'
  const setTab = (value) => setParams(value === 'overview' ? {} : { tab: value })
  const [modal, setModal] = useState(null)
  useEvent('case.updated', (e) => { if (e.case_id === caseId) reload() })
  useEvent('task.updated', () => reload())
  useEvent('document.updated', (e) => { if (e.case_id === caseId) reload() })

  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const base = isLawyer ? '/lawyer' : '/client'
  const other = isLawyer ? c.client : c.lawyer
  const openTasks = c.tasks.filter((t) => t.status === 'open').length
  const date = params.get('hearing')
  const docId = params.get('document')
  const source = isLawyer && date && c.documents.find((d) =>
    (!docId || docId === d.id) && d.fields?.next_dates?.includes(date))
  const listed = source && c.hearings.some((h) => h.status !== 'cancelled' && dayKey(h.starts_at) === date)
  const review = source && !listed && date >= dayKey(new Date()) && c.status !== 'closed' && !modal

  return (
    <div className="page">
      <Link to={`${base}/cases`} className="btn btn-ghost btn-sm mb-16"><ArrowLeft />{isLawyer ? 'All cases' : 'My cases'}</Link>
      <div className="page-head" style={{ alignItems: 'flex-start' }}>
        <div className="grow">
          <div className="row wrap gap-4 mb-8">
            <span className="badge">{c.case_type_label}</span>
            {c.status !== 'open' && <span className="badge badge-solid">{c.status === 'closed' ? 'Closed' : 'On hold'}</span>}
            {c.priority === 'high' && isLawyer && <span className="badge">High priority</span>}
          </div>
          <h1>{c.title}</h1>
          <p>{[c.case_number, c.court_name || c.court_type_label, `${isLawyer ? 'Client' : 'Lawyer'}: ${other?.name}`].filter(Boolean).join(' · ')}</p>
        </div>
        <div className="row wrap">
          {c.conversation_id && <Link to={`${base}/messages?c=${c.conversation_id}`} className="btn"><MessageSquare />Message</Link>}
          {isLawyer && <button className="btn" onClick={() => setModal('edit')}>Edit</button>}
          {isLawyer && <button className="btn" onClick={() => setModal('task')}><ListChecks />Add task</button>}
          {isLawyer && c.status !== 'closed' && <button className="btn btn-primary" onClick={() => setModal('hearing')}><Gavel />Add hearing</button>}
        </div>
      </div>

      {isLawyer && date && !review && !modal && <div className="notice mb-16">
        {listed ? 'A hearing is already on file for this date.' : 'This date suggestion is no longer available. Check the case documents.'}
        <button className="btn btn-sm" onClick={() => setTab(listed ? 'hearings' : 'documents')}>{listed ? 'View hearings' : 'View documents'}</button>
      </div>}
      {review && <HearingModal caseId={c.id} suggestion={{ date, doc: source }} onClose={() => setTab('hearings')} onSaved={reload} />}
      <div className="grid-3 mb-16" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
        <div className="stat"><span className="lbl">Stage {c.stage_index} of {c.stage_count}</span><b style={{ fontSize: 17 }}>{c.stage_label}</b><ProgressBar value={c.progress} /></div>
        <div className="stat"><span className="lbl">Next hearing</span>
          {c.next_hearing ? <><b style={{ fontSize: 17 }}>{fmtDateTime(c.next_hearing.starts_at)}</b><span className="small muted ellipsis">{c.next_hearing.purpose}{c.next_hearing.court_hall ? ` · Hall ${c.next_hearing.court_hall}` : ''}</span></> : <b style={{ fontSize: 17 }} className="muted">Not fixed yet</b>}
        </div>
        <div className="stat"><span className="lbl">{isLawyer ? 'Open tasks' : 'Things for you to do'}</span><b style={{ fontSize: 17 }}>{openTasks}</b><span className="small muted">{c.documents.length} document{c.documents.length === 1 ? '' : 's'}</span></div>
      </div>

      <Tabs value={tab} onChange={setTab} tabs={[
        { value: 'overview', label: 'Overview' }, { value: 'hearings', label: 'Hearings', count: c.hearings.length },
        { value: 'tasks', label: isLawyer ? 'Tasks' : 'To do', count: openTasks }, { value: 'documents', label: 'Documents', count: c.documents.length },
        { value: 'notes', label: isLawyer ? 'Notes' : 'Updates', count: c.notes.length }, { value: 'timeline', label: 'Timeline' },
        { value: 'billing', label: 'Billing' },
        ...(isLawyer ? [{ value: 'evidence', label: 'Evidence' }, { value: 'memory', label: 'Search' }] : []),
      ]} />
      <div className="mt-24">
        {tab === 'overview' && (
          <div className="grid-2" style={{ gridTemplateColumns: 'minmax(0, 1.3fr) minmax(0, 1fr)', alignItems: 'start' }}>
            <div className="col gap-16">
              <Brief c={c} isLawyer={isLawyer} onChanged={reload} />
              <CaseAssistant caseId={c.id} isLawyer={isLawyer} language={user.preferred_language} />
              {c.description && <div className="card card-pad"><h3 className="mb-8">Background</h3><p className="prewrap" style={{ color: 'var(--fg-2)', lineHeight: 1.65 }}>{c.description}</p></div>}
            </div>
            <div className="col gap-16">
              <div className="card card-pad"><h3 className="mb-16">{c.track_label} - stages</h3><Stages c={c} isLawyer={isLawyer} onChanged={reload} /></div>
              <div className="card card-pad">
                <h3 className="mb-12">Details</h3>
                <dl className="kv">
                  {c.case_number && <><dt>Case no.</dt><dd>{c.case_number}</dd></>}
                  {c.cnr_number && <><dt>CNR</dt><dd className="mono">{c.cnr_number}</dd></>}
                  <dt>Area</dt><dd>{c.practice_area_label}</dd>
                  {c.court_type_label && <><dt>Forum</dt><dd>{c.court_type_label}</dd></>}
                  {c.court_name && <><dt>Court</dt><dd>{c.court_name}</dd></>}
                  {c.judge && <><dt>Judge</dt><dd>{c.judge}</dd></>}
                  {c.client_role && <><dt>{isLawyer ? 'Client is' : 'You are the'}</dt><dd>{c.client_role}</dd></>}
                  {c.opposing_party && <><dt>Other side</dt><dd>{c.opposing_party}</dd></>}
                  {isLawyer && c.opposing_counsel && <><dt>Their counsel</dt><dd>{c.opposing_counsel}</dd></>}
                  {c.acts_sections.length > 0 && <><dt>Law</dt><dd>{c.acts_sections.join(', ')}</dd></>}
                  {c.filing_date && <><dt>Filed on</dt><dd>{fmtDate(`${c.filing_date}T12:00:00+05:30`, { year: true })}</dd></>}
                  {c.outcome && <><dt>Outcome</dt><dd>{c.outcome}</dd></>}
                </dl>
              </div>
            </div>
          </div>
        )}
        {tab === 'hearings' && <>
          <div className="card"><Hearings c={c} isLawyer={isLawyer} onChanged={reload} /></div>
          {isLawyer && <CourtRecords key={c.id} matter={c} onChange={reload} />}
        </>}
        {tab === 'tasks' && <div className="card">{isLawyer && <div className="card-head"><span className="small muted">Clients can see only tasks assigned to them.</span><button className="btn btn-sm" onClick={() => setModal('task')}><Plus />Add task</button></div>}<TaskList tasks={c.tasks} caseTitle={c.title} isLawyer={isLawyer} onChanged={reload} /></div>}
        {tab === 'billing' && <Suspense fallback={<PageLoader />}><Billing key={c.id} matter={c} /></Suspense>}
        {isLawyer && tab === 'evidence' && <Suspense fallback={<PageLoader />}><Evidence key={c.id} matter={c} reload={reload} onFiles={() => setTab('documents')} /></Suspense>}
        {tab === 'documents' && <div className="col gap-16"><UploadZone target={{ case_id: c.id }} onUploaded={reload} compact /><div className="card"><DocumentList docs={c.documents} onChanged={reload} showCase={false} /></div></div>}
        {tab === 'notes' && <Notes c={c} isLawyer={isLawyer} onChanged={reload} />}
        {tab === 'timeline' && <div className="card card-pad"><Timeline caseId={c.id} /></div>}
        {tab === 'memory' && <MemorySearch caseId={c.id} />}
      </div>

      {modal === 'hearing' && <HearingModal caseId={c.id} onClose={() => setModal(null)} onSaved={reload} />}
      {modal === 'task' && <TaskModal caseId={c.id} caseTitle={c.title} hearing={c.next_hearing} onClose={() => setModal(null)} onSaved={reload} />}
      {modal === 'edit' && <EditCaseModal c={c} onClose={() => setModal(null)} onSaved={reload} />}
    </div>
  )
}
