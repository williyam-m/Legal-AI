import { useState } from 'react'
import { ArrowDown, ArrowUp, Download, Files, Plus } from 'lucide-react'
import { TaskModal } from '../../components/TaskTools'
import HearingPlan from './HearingPlan'
import { Empty, Field, Tabs, useToast } from '../../components/ui'
import { api, downloadFile } from '../../lib/api'
import '../../styles/records.css'

function Signals({ result, source, onTask }) {
  return <div className="col gap-12">
    <p className="notice">{result.deadlines.length} possible deadlines · {result.conflicts.length} statement pairs to compare. Check each finding against the original.</p>
    {result.skipped.length > 0 && <p>Unreadable text · {result.skipped.join(', ')}</p>}
    {result.deadlines.map((row, i) => <article className="card card-pad col gap-8" key={i}>
      <div className="row between wrap"><b>{row.date}</b>{source(row.id)}</div>
      <p className="record-excerpt">{row.quote}</p>
      <div><button className="btn btn-sm" onClick={() => onTask(row)}><Plus />Review deadline</button></div>
    </article>)}
    {result.conflicts.map((pair, i) => <article className="card card-pad col gap-12" key={i}>
      <b>{pair.reason}</b>
      <div className="grid-2">{[pair.first, pair.second].map(row => <div key={row.id} className="col gap-8">
        {source(row.id)}<p className="record-excerpt">{row.quote}</p>
      </div>)}</div>
    </article>)}
  </div>
}

function BookIndex({ result, source }) {
  return <div className="card card-pad col gap-12">
    <h3>Index · {result.page_count} pages</h3>
    {result.sections.map((s, i) => <div key={s.id} className="row between wrap">
      <span>{i+1}. {source(s.id)}</span><span className="badge">Pages {s.first}–{s.last}</span>
    </div>)}
    {result.checks.map((r, i) => <div className="record-excerpt col gap-8" key={i}>
      <b>{r.result}</b><p>{r.line}</p>
      {r.file_id && source(r.file_id, r.original)}
      {r.excerpt && <p className="small muted">{r.excerpt}</p>}
      {!!r.alternatives?.length && <span>Also check book pages {r.alternatives.join(', ')}</span>}
    </div>)}
  </div>
}

export default function Evidence({ matter, reload, onFiles }) {
  const [mode, setMode] = useState('evidence')
  const [ids, setIds] = useState([])
  const [notes, setNotes] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [task, setTask] = useState(null)
  const toast = useToast()
  const book = mode === 'paper-book'
  const files = matter.documents.filter(d => d.status === 'ready' && (!book || d.mime_type === 'application/pdf'))
  const selected = ids.map(id => files.find(d => d.id === id)).filter(Boolean)
  const source = (id, page) => {
    const doc = files.find(d => d.id === id)
    return doc ? <a className="link small" href={doc.url + (page ? `#page=${page}` : '')} target="_blank" rel="noreferrer">
      {doc.name}{page ? ` · Original page ${page}` : ''} ↗</a> : <span>Source unavailable</span>
  }
  const change = next => { setIds(next); setResult(null) }
  const move = (index, delta) => {
    const next = [...ids]
    next.splice(index+delta, 0, ...next.splice(index, 1))
    change(next)
  }
  const run = async (download = false) => {
    setBusy(true)
    try {
      const path = `/cases/${matter.id}/${mode}`
      const body = { documents: ids, ...(book ? { notes } : {}) }
      if (download) await downloadFile(path, 'paper-book.pdf', { download: true }, body)
      else setResult(await api(path, { method: 'POST', body }))
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <section className="record-page col gap-16">
    <div className="card card-pad col gap-16">
      <div className="row wrap between"><h3>Evidence desk</h3>
        <Tabs value={mode} onChange={v => { if (!busy && v !== mode) { setMode(v); change([]) } }}
          tabs={[{ value: 'evidence', label: 'Compare records' }, { value: 'paper-book', label: 'Paper book' },
            { value: 'proof', label: 'Hearing plan' }]} /></div>
      {mode === 'proof' ? <HearingPlan matter={matter} files={files} reload={reload} /> : <>
      <p className="small muted">{book
        ? 'Arrange up to 20 PDFs, 100 original pages and 40 MB. The first page is a clickable index. Export renders working copies. Keep originals for signatures and metadata.'
        : 'Find explicit deadline phrases and similarly worded statements with different amounts, dates or negations. Checks the first 120,000 characters per file. Review the original for relative dates and other discrepancies.'}</p>
      {!files.length ? <Empty icon={Files} title={book ? 'No processed PDFs' : 'No processed files'} action={<button className="btn btn-sm" onClick={onFiles}>Open documents</button>}>
        Add files to the case and wait for processing to finish.
      </Empty> : <>
        <div className="row between wrap"><b className="small">{selected.length} of {files.length} selected</b>
          <button disabled={busy} className="btn btn-sm" onClick={() => change(ids.length ? [] : files.slice(0,20).map(d => d.id))}>{ids.length ? 'Clear' : files.length > 20 ? 'Select first 20' : 'Select all'}</button></div>
        <div className="record-files">{[...selected, ...files.filter(d => !ids.includes(d.id))].map(doc => {
          const index = ids.indexOf(doc.id)
          return <div className="row between gap-8" key={doc.id}>
            <label className="check grow"><input type="checkbox" checked={index >= 0} disabled={busy || (index < 0 && ids.length >= 20)}
              onChange={e => change(e.target.checked ? [...ids, doc.id] : ids.filter(id => id !== doc.id))} />
              <span>{book && index >= 0 && `${index+1}. `}{doc.name}<small className="muted"> · {doc.visibility === 'internal' ? 'Internal' : 'Shared'}</small></span>
            </label>
            {book && index >= 0 && <div className="row gap-4">
              <button className="btn btn-sm btn-icon" aria-label={`Move ${doc.name} up`} disabled={busy || index === 0} onClick={() => move(index, -1)}><ArrowUp /></button>
              <button className="btn btn-sm btn-icon" aria-label={`Move ${doc.name} down`} disabled={busy || index === ids.length-1} onClick={() => move(index, 1)}><ArrowDown /></button>
            </div>}
          </div>
        })}</div>
        {book && <Field label="Check argument references" hint="Optional. One page and exact double-quoted passage per line. Scans without a text layer need visual inspection.">
          <textarea className="textarea" rows={3} value={notes} placeholder="Page 2 “Payment was received”" disabled={busy} maxLength={16000}
            onChange={e => { setNotes(e.target.value); setResult(null) }} />
        </Field>}
        {ids.length !== selected.length && <p className="notice">The case files changed. Clear and select them again.</p>}
        <div className="row wrap"><button className="btn btn-primary" disabled={!ids.length || ids.length !== selected.length || busy} onClick={() => run()}>
          {busy && <span className="spinner" />}{book ? 'Build index & check' : 'Review evidence'}</button>
          {book && result && <button className="btn" disabled={busy || ids.length !== selected.length} onClick={() => run(true)}><Download />Download paper book</button>}
        </div>
      </>}
      </>}
    </div>
    {result && (book ? <BookIndex result={result} source={source} /> : <Signals result={result} source={source} onTask={setTask} />)}
    {task && <TaskModal caseId={matter.id} caseTitle={matter.title} onClose={() => setTask(null)} onSaved={reload}
      initial={{ source_document_id: task.id, date: task.date, time: '', title: 'Review deadline · ' + task.name.slice(0,160), kind: 'filing',
        description: task.name + '\n' + task.quote, priority: 'high' }} />}
  </section>
}
