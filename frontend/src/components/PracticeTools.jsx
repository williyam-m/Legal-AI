import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BookmarkPlus, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { useApi } from '../lib/hooks'
import { Confirm, ErrorState, Field, Modal, useToast } from './ui'
import '../styles/practice.css'

export function TemplateShelf({ kind, title, value, onChoose, disabled = false }) {
  const toast = useToast()
  const { data, error, reload } = useApi('/practice-templates', { query: { kind } })
  const [dialog, setDialog] = useState(null)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      await api('/practice-templates', { method: 'POST', body: { name, kind, ...value } })
      toast('Saved to practice templates')
      setDialog(null)
      reload()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <div className="col gap-8">
    <div className="row between wrap">
      <b className="small">{title}</b>
      <button type="button" className="btn btn-sm" disabled={disabled} onClick={() => { setName(''); setDialog('new') }}>
        <BookmarkPlus />Save template
      </button>
    </div>
    {error && <ErrorState error={error} onRetry={reload} />}
    <div className="chips">
      {data?.map(t => <div key={t.id} className="row gap-4">
        <button type="button" className="btn btn-sm btn-wrap" onClick={() => onChoose(t)}>{t.name}</button>
        {t.can_delete && <button type="button" className="btn btn-ghost btn-icon btn-sm" aria-label={`Delete ${t.name}`} onClick={() => setDialog(t)}><Trash2 /></button>}
      </div>)}
    </div>
    {dialog === 'new' && <Modal title="Save practice template" onClose={busy ? undefined : () => setDialog(null)}
      footer={<button className="btn btn-primary" disabled={busy || name.trim().length < 2} onClick={save}>Save to practice</button>}>
      <Field label="Template name"><input className="input" value={name} maxLength={100} onChange={e => setName(e.target.value)} /></Field>
      <p className="small muted">Everyone in this practice can reuse the {kind === 'workflow' ? 'task titles, offsets, priorities and recipients' : kind === 'table' ? 'column names' : 'question'}. Remove client details before saving.</p>
      <div className="notice small prewrap">{value.prompt || value.columns?.join(' · ') || value.steps?.map(s => s.title).join('\n')}</div>
    </Modal>}
    {dialog?.id && <Confirm title="Delete shared template?" message={dialog.name} danger confirmLabel="Delete template"
      onClose={() => setDialog(null)} onConfirm={async () => { await api('/practice-templates/' + dialog.id, { method: 'DELETE' }); setDialog(null); reload() }} />}
  </div>
}

export function FileLink({ id, caseId, children }) {
  const { data, error } = useApi('/documents/' + id)
  if (error || (data && data.case_id !== caseId)) return <span className="muted">{children} · Unavailable</span>
  return data?.id === id && <a className="link" href={data.url} rel="noreferrer" target="_blank">{children} ↗</a>
}

export function CaseSelect({ caseId, onChange, optional = false }) {
  const { data, error, reload } = useApi('/cases')
  if (error) return <ErrorState error={error} onRetry={reload} />
  return <Field label="Case"><select className="select" value={caseId || ''} onChange={e => onChange(e.target.value)}>
    <option value="">{optional ? 'All cases' : 'Choose a case'}</option>
    {data?.map(c => <option key={c.id} value={c.id}>{c.title} · {c.client?.name}</option>)}
  </select></Field>
}

export function FileSelect({ caseId, value, onChange, label, placeholder = 'Choose a ready case file' }) {
  const { data, error, reload } = useApi('/documents', { query: { case_id: caseId }, enabled: !!caseId })
  if (error) return <ErrorState error={error} onRetry={reload} />
  return <Field label={label}>
    <select className="select" disabled={!caseId} value={value} onChange={e => onChange(e.target.value)}>
      <option value="">{placeholder}</option>
      {data?.filter(d => d.status === 'ready' && d.case_id === caseId).map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
    </select>
  </Field>
}

export function MatterLinks({ id }) {
  return <div className="row wrap gap-8 mb-16">
    <Link to={`/lawyer/contracts?case=${id}`} className="btn btn-sm">Contracts</Link>
    <Link to={`/lawyer/workflows?case=${id}`} className="btn btn-sm">Workflows</Link>
    <Link to={`/lawyer/dispatches?case=${id}`} className="btn btn-sm">Dispatches</Link>
    <Link to={`/lawyer/review?case=${id}&tool=chronology`} className="btn btn-sm">Build chronology</Link>
  </div>
}
