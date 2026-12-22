import { useState } from 'react'
import { api } from '../lib/api'
import { useApi } from '../lib/hooks'
import { useEvent } from '../lib/realtime'
import { ErrorState, Field, Modal, useToast } from './ui'

export default function SubmissionReview({ task, onClose, onChanged }) {
  const doc = useApi(`/documents/${task.document_id}`)
  const evidence = task.assignee === 'lawyer'
  const types = useApi(evidence ? null : '/tasks/document-types')
  const [reason, setReason] = useState('')
  const [saving, setSaving] = useState(false)
  const toast = useToast()
  useEvent('document.updated', () => doc.reload())
  const d = doc.data
  const decide = async decision => {
    setSaving(true)
    try {
      await api(`/tasks/${task.id}/review`, { method: 'POST', body: { decision, document_id: task.document_id, reason } })
      toast(decision === 'accept' ? 'Document accepted' : 'Correction requested')
      onChanged()
      onClose()
    } catch (e) { toast(e.message, { error: true }) } finally { setSaving(false) }
  }
  if (evidence) return <Modal title="Task source" onClose={onClose}>
    {doc.loading && <span className="spinner" />}
    {doc.error && <ErrorState error={doc.error} onRetry={doc.reload} />}
    {d && <><a className="link" target="_blank" rel="noreferrer" href={d.url}>Open {d.name} ↗</a>
      <p className="small prewrap">{task.description}</p></>}
  </Modal>
  return <Modal title="Review submission" onClose={saving ? undefined : onClose} footer={<>
    <button className="btn" disabled={saving || !reason.trim()} onClick={() => decide('return')}>Request correction</button>
    <button className="btn btn-primary" disabled={saving || d?.status !== 'ready'} onClick={() => decide('accept')}>Accept file</button>
  </>}>
    <b>{task.title}</b>
    <p className="small">Expected · {types.data?.[task.expected_type] || task.expected_type}</p>
    {doc.loading && <span className="spinner" />}
    {doc.error && <ErrorState error={doc.error} onRetry={doc.reload} />}
    {d && <>
      <a className="link" target="_blank" rel="noreferrer" href={d.url}>Open {d.name} ↗</a>
      {d.status === 'ready' ? <>
        <div className="notice">{d.doc_type === task.expected_type ? 'Suggested type matches' : 'Possible type mismatch'} · {d.doc_type_label || 'Unclassified'}. Check the original before accepting.</div>
        <p className="small prewrap">{d.summary}</p>
      </> : <div className="row">{d.status === 'failed' ? 'Processing failed' : 'Processing upload…'}<button className="btn btn-sm" onClick={() => doc.reload()}>Refresh</button></div>}
    </>}
    <Field label="Correction instructions" hint="Required when returning a file. The client receives these instructions.">
      <textarea className="textarea" maxLength={600} value={reason} onChange={e => setReason(e.target.value)} />
    </Field>
  </Modal>
}
