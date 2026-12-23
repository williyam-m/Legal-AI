import { useRef, useState } from 'react'
import { Download, Search, Trash2 } from 'lucide-react'
import { api, downloadFile } from '../lib/api'
import { fmtDate } from '../lib/format'
import { Confirm, Field, useToast } from './ui'
import '../styles/practice.css'

export function FileToolbar({ docs, filters, setFilters, selected, setSelected, onChanged }) {
  const toast = useToast()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const cases = new Set(selected.map(d => d.case_id))
  const labels = [...new Set(docs.flatMap(d => d.labels || []))].sort()
  const run = async action => {
    const body = { case_id: selected[0].case_id, documents: selected.map(d => d.id) }
    setBusy(true)
    try {
      if (action === 'archive') await downloadFile('/documents/archive', 'case-files.zip', null, body)
      else {
        await api('/documents/labels', { method: 'POST', body: { ...body, action, label: name.trim() } })
        toast('Labels updated')
        setSelected([]); setName(''); setFilters({ ...filters, label: '' }); onChanged?.()
      }
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <div className="card-pad col gap-12 file-work">
    <div className="grid-2">
      <div className="input-icon"><Search /><input className="input" aria-label="Search documents" value={filters.q} placeholder="Search file, case or summary"
        onChange={e => setFilters({ ...filters, q: e.target.value })} /></div>
      <div className="row">
        <select className="select" aria-label="Filter by label" value={filters.label} onChange={e => setFilters({ ...filters, label: e.target.value })}>
          <option value="">All labels</option>{labels.map(l => <option key={l}>{l}</option>)}
        </select>
        <select className="select" aria-label="File order" value={filters.order} onChange={e => setFilters({ ...filters, order: e.target.value })}>
          <option value="new">Newest</option><option value="name">Name</option><option value="type">File type</option><option value="notes">Most notes</option>
        </select>
      </div>
    </div>
    <div className="row between wrap">
      <button className="btn btn-sm" onClick={() => setFilters({ ...filters, picking: !filters.picking })}>{filters.picking ? 'Finish organizing' : 'Organize files'}</button>
      <span className="tiny muted">Practice labels and notes stay private.</span>
    </div>
    {filters.picking && <>
      <div className="row wrap small">
        <b>{selected.length} selected</b>
        <button className="btn btn-sm" onClick={() => setSelected(filterFiles(docs, filters).slice(0, 50).map(d => d.id))}>Select first 50</button>
        <button className="btn btn-sm" onClick={() => setSelected([])}>Clear</button>
      </div>
      {cases.size > 1 ? <p className="notice small">Select files from one case at a time.</p> : selected.length > 0 &&
        <div className="col gap-8" inert={busy}>
          <Field label="Practice label"><input className="input" value={name} maxLength={60} placeholder="e.g. Witness statements" onChange={e => setName(e.target.value)} /></Field>
          <div className="row wrap">
            <button className="btn btn-sm" disabled={!name.trim()} onClick={() => run('add')}>Add label</button>
            <button className="btn btn-sm" disabled={!name.trim()} onClick={() => run('remove')}>Remove label</button>
            <button className="btn btn-sm" onClick={() => run('classify')}>Label by detected type</button>
            <button className="btn btn-sm btn-primary" disabled={!selected[0].case_id} onClick={() => run('archive')}><Download />Download ZIP</button>
          </div>
          <p className="tiny muted">ZIP includes original files, including private ones, grouped by first label or detected type. Limit 40 MB. Review before sharing.</p>
        </div>}
    </>}
  </div>
}

export function filterFiles(docs, filters) {
  const q = filters.q.trim().toLowerCase()
  const rows = docs.filter(d => (!filters.label || d.labels?.includes(filters.label)) &&
    [d.name, d.original_name, d.case_title, d.doc_type_label, d.summary, ...(d.labels || [])].join(' ').toLowerCase().includes(q))
  if (filters.order === 'name') rows.sort((a, b) => a.name.localeCompare(b.name))
  if (filters.order === 'type') rows.sort((a, b) => (a.doc_type_label || '').localeCompare(b.doc_type_label || ''))
  if (filters.order === 'notes') rows.sort((a, b) => b.note_count - a.note_count)
  return rows
}

export function FileNotes({ file, onChanged }) {
  const toast = useToast()
  const [quote, setQuote] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [remove, setRemove] = useState(null)
  const passage = useRef(null)
  const capture = e => {
    const el = e.currentTarget
    if (el.selectionStart !== el.selectionEnd) setQuote(el.value.slice(el.selectionStart, el.selectionEnd))
  }
  const path = `/documents/${file.id}/notes`
  const save = async () => {
    setBusy(true)
    try {
      await api(path, { method: 'POST', body: { note, quote } })
      setQuote(''); setNote(''); await onChanged(); toast('Note saved')
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  const locate = item => {
    const el = passage.current
    const start = el.value.indexOf(item.quote)
    if (start < 0) return toast('The passage is missing from the current extraction.', { error: true })
    el.focus()
    el.setSelectionRange(start, start + item.quote.length)
    setQuote(item.quote)
  }
  return <details className="record-notes">
    <summary className="small">Extracted text and practice notes ({file.notes?.length || 0})</summary>
    <div className="col gap-12 mt-8">
      <p className="small muted">Select up to 1,200 characters to annotate. Notes stay private to your practice.</p>
      <textarea className="textarea" rows={8} ref={passage} readOnly aria-label="Extracted text" value={file.text_preview}
        onSelect={capture} onBlur={capture} onMouseUp={capture} onKeyUp={capture} />
      {quote && <div className="notice small">{quote.length > 1200 ? 'Choose a shorter passage.' : quote}</div>}
      <Field label="Practice note"><textarea className="textarea" rows={2} maxLength={1500} value={note} onChange={e => setNote(e.target.value)} /></Field>
      <div><button className="btn btn-sm" disabled={busy || !note.trim() || quote.trim().length < 2 || quote.length > 1200} onClick={save}>Save passage note</button></div>
      {file.notes?.map(n => <div key={n.id} className="card card-pad col gap-8 small">
        <p className="quote">{n.quote}</p><p className="prewrap">{n.note}</p>
        <div className="row wrap between"><span className="tiny muted">{n.author} · {fmtDate(n.at)}</span>
          <button className="btn btn-sm" onClick={() => locate(n)}>Find passage</button>
          <button className="btn btn-sm btn-icon btn-ghost" aria-label="Delete passage note" onClick={() => setRemove(n.id)}><Trash2 /></button>
        </div>
      </div>)}
    </div>
    {remove && <Confirm danger title="Delete passage note?" message="The original file stays unchanged." confirmLabel="Delete note"
      onClose={() => setRemove(null)} onConfirm={async () => { await api(path + '/' + remove, { method: 'DELETE' }); setRemove(null); await onChanged() }} />}
  </details>
}
