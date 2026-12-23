import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Package, Plus } from 'lucide-react'
import { CaseSelect, FileSelect } from '../../components/PracticeTools'
import { Empty, ErrorState, Field, Modal, PageLoader, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { fmtDateTime } from '../../lib/format'
import { useApi } from '../../lib/hooks'

const states = { sent: 'Sent', transit: 'In transit', failed: 'Delivery failed', delivered: 'Delivered', returned: 'Returned', cancelled: 'Cancelled' }
const closed = ['delivered', 'returned', 'cancelled']

function Attachment({ file }) {
  return file.url ? <a className="link" href={file.url} rel="noreferrer" target="_blank">{file.name} ↗</a>
    : <span className="muted">{file.name} · Unavailable</span>
}

export default function Dispatches() {
  const [params, setParams] = useSearchParams()
  const id = params.get('case') || ''
  const [editing, setEditing] = useState(null)
  const [filter, setFilter] = useState('')
  const [q, setQ] = useState('')
  const list = useApi('/dispatches', { query: { case_id: id } })
  const rows = list.data?.filter(r => (!filter || r.status === filter) &&
    [r.recipient, r.carrier, r.tracking, r.document.name].join(' ').toLowerCase().includes(q.toLowerCase().trim()))
  return <div className="page practice-page">
    <div className="page-head">
      <div><h1>Dispatches</h1><p>Record shipments and proof of delivery from your carrier. Update each package manually.</p></div>
      <button className="btn btn-primary" onClick={() => setEditing({ case_id: id })}><Plus />Log shipment</button>
    </div>
    <div className="practice-search mb-16">
      <Field label="Tracking number, recipient, file or carrier"><input className="input" value={q} onChange={e => setQ(e.target.value)} /></Field>
      <CaseSelect optional caseId={id} onChange={next => setParams(next ? { case: next } : {})} />
    </div>
    <div className="chips mb-16">{Object.entries({ '': 'All', ...states }).map(([key, label]) =>
      <button className={`chip ${filter === key ? 'on' : ''}`} key={key} onClick={() => setFilter(key)}>{label}</button>)}</div>
    {list.loading ? <PageLoader /> : list.error ? <ErrorState error={list.error} onRetry={list.reload} /> :
      !rows.length ? <div className="card"><Empty icon={Package} title="No matching shipments" /></div> :
        <div className="col gap-12">{rows.map(r => <article className="card card-pad col gap-8" key={r.id}>
          <div className="row between wrap"><h3>{r.carrier} · {r.tracking}</h3><span className="badge">{states[r.status]}</span></div>
          <p>To {r.recipient} · <Link className="link" to={'/lawyer/cases/' + r.case_id}>{r.case_title}</Link></p>
          <div><Attachment file={r.document} /></div>
          <details>
            <summary className="small">History · {r.history.length} entries</summary>
            {r.history.map((h, i) => <div key={i} className="small mt-8">
              <b>{states[h.status]}</b> · {fmtDateTime(h.at)} · {h.by}<p className="prewrap">{h.note}</p>
              {h.proof && <Attachment file={h.proof} />}
            </div>)}
          </details>
          {!closed.includes(r.status) && <div><button className="btn btn-sm" onClick={() => setEditing(r)}>Update delivery</button></div>}
        </article>)}</div>}
    {editing && <Editor row={editing} close={() => setEditing(null)} reload={list.reload} />}
  </div>
}

function Editor({ row, close, reload }) {
  const [form, setForm] = useState(row.id ? { status: 'transit', note: '', proof_id: null, revision: row.revision }
    : { case_id: row.case_id, recipient: '', carrier: '', tracking: '', document_id: '' })
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const set = patch => setForm(f => ({ ...f, ...patch }))
  const save = async () => {
    setBusy(true)
    try {
      await api(row.id ? '/dispatches/' + row.id : '/dispatches', { method: 'POST', body: form })
      close(); reload(); toast('Shipment recorded')
    } catch (e) { toast(e.message, { error: true }); if (e.status === 409) { close(); reload() } } finally { setBusy(false) }
  }
  return <Modal title={row.id ? 'Update delivery' : 'Log shipment'} onClose={busy ? undefined : close}
    footer={<button className="btn btn-primary" disabled={busy} onClick={save}>Save record</button>}>
    {row.id ? <>
      <Field label="Carrier status"><select className="select" value={form.status} onChange={e => set({ status: e.target.value })}>
        {Object.entries(states).slice(1).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></Field>
      <Field label="Delivery details"><textarea className="textarea" maxLength={1000} rows={3} value={form.note} onChange={e => set({ note: e.target.value })} /></Field>
      <FileSelect label="Proof (optional)" caseId={row.case_id} value={form.proof_id || ''} onChange={v => set({ proof_id: v || null })} />
      {closed.includes(form.status) && <p className="notice">This status will close the shipment.</p>}
    </> : <>
      <CaseSelect caseId={form.case_id} onChange={v => set({ case_id: v, document_id: '' })} />
      <FileSelect label="Document sent" caseId={form.case_id} value={form.document_id} onChange={v => set({ document_id: v })} />
      {Object.entries({ recipient: 'Recipient', carrier: 'Carrier', tracking: 'Tracking number' }).map(([key, label]) =>
        <Field label={label} key={key}><input className="input" maxLength={100} value={form[key]} onChange={e => set({ [key]: e.target.value })} /></Field>)}
    </>}
  </Modal>
}
