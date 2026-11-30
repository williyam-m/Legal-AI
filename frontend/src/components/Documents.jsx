import { Fragment, useEffect, useRef, useState } from 'react'
import { Download, Eye, EyeOff, FileText, RefreshCw, ScanText, Trash2, Upload } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fileSize, fmtDate, inr, timeAgo } from '../lib/format'
import { useEvent } from '../lib/realtime'
import { Confirm, Empty, Modal, useToast } from './ui'

const EXT = (name) => (name.split('.').pop() || 'doc').slice(0, 4)
const FIELD_LABELS = {
  case_numbers: 'Case numbers', cnr_numbers: 'CNR', fir_numbers: 'FIR', sections: 'Sections', amounts: 'Amounts',
  dates: 'Dates', next_dates: 'Next date', courts: 'Court', police_stations: 'Police station', parties: 'Parties',
  action_items: 'To do', deadlines: 'Deadlines',
}
const showValue = (k, v) => {
  if (k === 'amounts') return v.map((n) => inr(n)).join(' · ')
  if (k === 'dates' || k === 'next_dates') return v.map((d) => fmtDate(`${d}T12:00:00+05:30`, { weekday: false, year: true })).join(' · ')
  return Array.isArray(v) ? v.map((x) => (typeof x === 'object' ? Object.values(x).join(' ') : x)).join(' · ') : String(v)
}

export function UploadZone({ target, onUploaded, compact = false }) {
  const toast = useToast()
  const input = useRef(null)
  const [drag, setDrag] = useState(false)
  const [busy, setBusy] = useState(false)
  const send = async (files) => {
    if (!files?.length) return
    setBusy(true)
    try {
      for (const file of files) {
        const form = new FormData()
        form.append('file', file)
        for (const [k, v] of Object.entries(target || {})) if (v) form.append(k, v)
        await api('/documents', { method: 'POST', form })
      }
      toast(files.length > 1 ? `${files.length} documents uploaded` : 'Document uploaded - reading it now')
      onUploaded?.()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <div className={`dropzone ${drag ? 'drag' : ''}`} style={compact ? { padding: 16 } : undefined} role="button" tabIndex={0}
      onClick={() => input.current?.click()} onKeyDown={(e) => { if (e.key === 'Enter') input.current?.click() }}
      onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); send([...e.dataTransfer.files]) }}>
      {busy ? <span className="spinner" style={{ margin: '0 auto 8px' }} /> : <Upload />}
      <b style={{ color: 'var(--fg)' }}>{busy ? 'Uploading…' : 'Upload documents'}</b>
      <div className="small">PDF, photos (JPG, PNG) or Word · up to 20 MB · scans are read automatically</div>
      <input ref={input} type="file" hidden multiple accept=".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff,.docx,.txt" onChange={(e) => { send([...e.target.files]); e.target.value = '' }} />
    </div>
  )
}

function DocDetail({ doc, onClose, onChanged }) {
  const { isLawyer } = useAuth()
  const toast = useToast()
  const [full, setFull] = useState(null)
  const [confirm, setConfirm] = useState(false)
  useEffect(() => { api(`/documents/${doc.id}`).then(setFull).catch(() => {}) }, [doc.id])
  const d = full || doc
  const fields = Object.entries(d.fields || {}).filter(([, v]) => (Array.isArray(v) ? v.length : v))
  const toggleVisibility = async () => {
    try { await api(`/documents/${d.id}`, { method: 'PATCH', body: { visibility: d.visibility === 'client' ? 'internal' : 'client' } }); onChanged(); onClose() } catch (e) { toast(e.message, { error: true }) }
  }
  return (
    <Modal wide title={d.name} onClose={onClose} footer={(
      <>
        {isLawyer && <button className="btn btn-ghost" onClick={toggleVisibility}>{d.visibility === 'client' ? <><EyeOff />Make private</> : <><Eye />Share with client</>}</button>}
        {isLawyer && d.status === 'failed' && <button className="btn" onClick={async () => { await api(`/documents/${d.id}/reprocess`, { method: 'POST' }); onChanged(); onClose() }}><RefreshCw />Try reading again</button>}
        <button className="btn btn-ghost" onClick={() => setConfirm(true)}><Trash2 />Delete</button>
        <a className="btn" href={d.url} target="_blank" rel="noreferrer"><Eye />Open</a>
        <a className="btn btn-primary" href={d.download_url}><Download />Download</a>
      </>
    )}>
      <div className="row wrap gap-4">
        {d.doc_type_label && <span className="badge badge-solid">{d.doc_type_label}</span>}
        <span className="badge">{d.visibility === 'client' ? 'Shared with client' : 'Private to lawyer'}</span>
        {d.page_count ? <span className="badge">{d.page_count} page{d.page_count > 1 ? 's' : ''}</span> : null}
        {d.ocr_used && <span className="badge"><ScanText />Read from a scan</span>}
        <span className="badge">{fileSize(d.size_bytes)}</span>
      </div>
      {d.status === 'processing' || d.status === 'uploaded' ? <div className="notice"><span className="spinner" />Reading this document…</div>
        : d.status === 'failed' ? <div className="notice strong">{d.error || "We couldn't read this document."}</div> : null}
      {d.summary && <div><div className="label mb-8">Summary</div><p style={{ lineHeight: 1.65 }}>{d.summary}</p></div>}
      {fields.length > 0 && (
        <div><div className="label mb-8">Key details found</div>
          <dl className="kv">{fields.map(([k, v]) => <Fragment key={k}><dt>{FIELD_LABELS[k] || k.replace(/_/g, ' ')}</dt><dd>{showValue(k, v)}</dd></Fragment>)}</dl>
        </div>
      )}
      {full?.text_preview && <details><summary className="small muted" style={{ cursor: 'pointer' }}>Show extracted text</summary><pre className="mono prewrap mt-8" style={{ maxHeight: 280, overflow: 'auto', background: 'var(--bg-soft)', padding: 12, borderRadius: 10 }}>{full.text_preview}</pre></details>}
      <p className="tiny muted">Uploaded {d.uploader_name ? `by ${d.uploader_name} ` : ''}on {fmtDate(d.created_at)}{d.case_title ? ` · ${d.case_title}` : ''}</p>
      {confirm && <Confirm title="Delete document?" danger confirmLabel="Delete" message="This removes the file for everyone who can see it." onClose={() => setConfirm(false)}
        onConfirm={async () => { await api(`/documents/${d.id}`, { method: 'DELETE' }); toast('Deleted'); onChanged(); onClose() }} />}
    </Modal>
  )
}

export function DocumentList({ docs, onChanged, showCase = true }) {
  const [open, setOpen] = useState(null)
  useEvent('document.updated', () => onChanged?.())
  if (!docs?.length) return <Empty icon={FileText} title="No documents yet">Uploaded documents are read automatically - dates, case numbers and amounts are picked out for you.</Empty>
  return (
    <>
      <div className="list">
        {docs.map((d) => (
          <div key={d.id} className="list-item clickable" onClick={() => setOpen(d)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') setOpen(d) }}>
            <span className="doc-icon">{EXT(d.original_name)}</span>
            <div className="grow">
              <div className="row gap-4"><b className="ellipsis">{d.name}</b>{d.visibility === 'internal' && <EyeOff size={13} className="muted" />}</div>
              <div className="small muted ellipsis">
                {d.status === 'ready' ? (d.doc_type_label || 'Document') : d.status === 'failed' ? "Couldn't read" : 'Reading…'}
                {showCase && d.case_title ? ` · ${d.case_title}` : ''} · {d.uploader_name || 'Uploaded'} · {timeAgo(d.created_at)}
              </div>
            </div>
            {(d.status === 'processing' || d.status === 'uploaded') && <span className="spinner" />}
          </div>
        ))}
      </div>
      {open && <DocDetail doc={open} onClose={() => setOpen(null)} onChanged={onChanged} />}
    </>
  )
}
