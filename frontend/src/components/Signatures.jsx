import { useState } from 'react'
import { Download, PenLine } from 'lucide-react'
import { api, downloadFile } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { useApi } from '../lib/hooks'
import { Empty, ErrorState, Field, Modal, PageLoader, useToast } from './ui'

export function Receipt({ id }) {
  const toast = useToast()
  if (!id) return null
  return <div className="row wrap"><button className="btn btn-sm" onClick={() => downloadFile(`/signatures/${id}/export`, 'signed-version.docx').catch(e => toast(e.message, { error: true }))}>
    <Download />Signed copy</button>
    <button className="btn btn-sm" onClick={() => downloadFile('/signatures/' + id + '/export', 'signature-record.json', { original: true }).catch(e => toast(e.message, { error: true }))}>
      <Download />Original text & record</button></div>
}

export function SignatureList() {
  const [offset, setOffset] = useState(0)
  const { loading, data, error, reload } = useApi('/signatures', { query: { offset } })
  if (loading) return <PageLoader />
  if (error) return <ErrorState error={error} onRetry={reload} />
  return <div className="card card-pad col gap-12">
    {!data.items.length && <Empty icon={PenLine} title="No signed versions">Signed copies are kept here when a draft changes or is deleted.</Empty>}
    {data.items.map(r => <div className="row between wrap" key={r.id}>
      <div className="grow"><b>{r.title} · v{r.version}</b><p className="small muted">{r.name} · {fmtDateTime(r.signed_at)} IST</p></div>
      <Receipt id={r.id} />
    </div>)}
    {(offset > 0 || data.more) && <div className="row">
      <button className="btn" disabled={!offset} onClick={() => setOffset(offset-15)}>Previous</button>
      <button className="btn" disabled={!data.more} onClick={() => setOffset(offset+15)}>Next</button>
    </div>}
  </div>
}

export function SignModal({ draft, onClose, onSigned }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async e => {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    if (busy) return
    setBusy(true)
    try {
      const body = { version: draft.version, name: form.get('name'), password: form.get('password'), consent: form.has('intent') }
      onSigned(await api(`/drafts/${draft.id}/sign`, { method: 'POST', body }))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return <Modal title={`Sign version ${draft.version}`} onClose={busy ? undefined : onClose} footer={<>
    <button className="btn" disabled={busy} onClick={onClose}>Cancel</button>
    <button className="btn btn-primary" disabled={busy} form="signature" type="submit">Confirm signature</button>
  </>}>
    <b>{draft.title}</b>
    <p className="small">Your typed name, consent, time and this version will be stored for you and the practice. This records your intent within Legal AI. Check any formal signing requirements with your lawyer.</p>
    <form id="signature" className="col gap-12" onSubmit={submit}>
      <Field label="Full name on your account"><input className="input" name="name" maxLength={120} required autoComplete="off" /></Field>
      <Field label="Account password"><input className="input" type="password" required name="password" autoComplete="current-password" /></Field>
      <label className="check"><input required type="checkbox" name="intent" />I have reviewed this version and intend to sign it electronically using my typed name.</label>
      {error && <p className="error-text" role="alert">{error}</p>}
    </form>
  </Modal>
}
