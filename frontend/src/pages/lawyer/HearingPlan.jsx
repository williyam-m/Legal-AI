import { useState } from 'react'
import { ArrowDown, ArrowUp, Download, Plus } from 'lucide-react'
import { api, downloadFile } from '../../lib/api'
import { fmtDateTime } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { Confirm, ErrorState, Field, Modal, PageLoader, useToast } from '../../components/ui'
import { TaskModal } from '../../components/TaskTools'

const blank = { issue: '', witness: '', questions: '', next_step: '', evidence: [] }
const positionLabel = value => value === 'supports' ? 'Supports' : 'Challenges'

function Passages({ rows, files, remove }) {
  return rows.map((r, i) => {
    const file = files.find(d => d.id === r.document_id)
    return <article className="col gap-8" key={i}>
      <div className="row between wrap small">
        <b>{positionLabel(r.position)}</b>
        {file ? <a className="link" target="_blank" rel="noreferrer" href={file.url}>{file.name} ↗</a> : <span>File unavailable</span>}
        {r.verified === false && <span className="notice">Recheck source</span>}
        {remove && <button className="btn btn-ghost btn-sm" onClick={() => remove(i)}>Remove passage</button>}
      </div>
      <p className="record-excerpt small">{r.quote}</p>
    </article>
  })
}

function PassagePicker({ files, path, onAdd }) {
  const [id, setId] = useState(files[0]?.id || '')
  const [phrase, setPhrase] = useState('')
  const [matches, setMatches] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const search = async () => {
    setBusy(true)
    setError('')
    try {
      setMatches(await api(path + '/find', { method: 'POST', body: { document_id: id, phrase } }))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  if (!files.length) return <p className="small muted">Add a processed document to link a passage.</p>
  return <div className="card card-pad col gap-12">
    <Field label="Case file"><select className="select" value={id} disabled={busy} onChange={e => { setId(e.target.value); setMatches(null) }}>
      {files.map(file => <option key={file.id} value={file.id}>{file.name}</option>)}
    </select></Field>
    <Field label="Find words in file" hint="Up to ten extracts from the document text. Verify against the original.">
      <input className="input" value={phrase} maxLength={150} disabled={busy} onChange={e => { setPhrase(e.target.value); setMatches(null) }}
        onKeyDown={e => { if (e.key === 'Enter' && phrase.trim().length >= 2) search() }} />
    </Field>
    <button className="btn btn-sm" disabled={busy || phrase.trim().length < 2} onClick={search}>Find passages</button>
    {error && <p className="error-text" role="alert">{error}</p>}
    {matches?.length === 0 && <p className="small muted">No matching text found.</p>}
    {matches?.map((quote, i) => <div key={i} className="col gap-8">
      <p className="record-excerpt small">{quote}</p>
      {quote.length < 8 ? <p className="small muted">Too little text to link.</p> : <div className="row wrap">
        {['supports', 'challenges'].map(position => <button key={position} className="btn btn-sm"
          onClick={() => { onAdd({ document_id: id, quote, position }); setMatches(null); setPhrase('') }}>
          {positionLabel(position)} issue</button>)}
      </div>}
    </div>)}
  </div>
}

function IssueModal({ initial, files, path, onSave, busy, close }) {
  const [f, set] = useState(initial || blank)
  const change = patch => set({ ...f, ...patch })
  return <Modal title={initial ? 'Edit issue' : 'Add issue'} wide onClose={busy ? undefined : close}
    footer={<button className="btn btn-primary" disabled={busy || f.issue.trim().length < 3} onClick={() => onSave(f)}>Save issue</button>}>
    <div className="col gap-12 record-page">
      <Field label="Fact or issue to establish"><input className="input" value={f.issue} maxLength={300} onChange={e => change({ issue: e.target.value })} /></Field>
      <Field label="Witness"><input className="input" value={f.witness} maxLength={150} onChange={e => change({ witness: e.target.value })} /></Field>
      <Field label="Witness questions"><textarea className="textarea" value={f.questions} maxLength={2000} rows={3} onChange={e => change({ questions: e.target.value })} /></Field>
      <Field label="Next step"><textarea className="textarea" rows={2} value={f.next_step} maxLength={800} onChange={e => change({ next_step: e.target.value })} /></Field>
      <b>Evidence · {f.evidence.length} / 10</b>
      <Passages rows={f.evidence} files={files} remove={index => change({ evidence: f.evidence.filter((_, i) => i !== index) })} />
      {f.evidence.length < 10 && <PassagePicker files={files} path={path} onAdd={r => change({ evidence: [...f.evidence, r] })} />}
    </div>
  </Modal>
}

const unsupported = item => !item.evidence.some(r => r.verified && r.position === 'supports')

export default function HearingPlan({ matter, files, reload }) {
  const path = '/cases/' + matter.id + '/proof'
  const { data, loading, error, setData, reload: refresh } = useApi(path)
  const [busy, setBusy] = useState(false)
  const [edit, setEdit] = useState(null)
  const [remove, setRemove] = useState(null)
  const [task, setTask] = useState(null)
  const [filter, setFilter] = useState('')
  const toast = useToast()
  if (error) return <ErrorState error={error} onRetry={refresh} />
  if (loading || !data) return <PageLoader />
  const items = data.items
  const save = async next => {
    if (busy) return
    setBusy(true)
    try {
      const rows = next.map(item => ({ ...item, evidence: item.evidence.map(({ document_id, quote, position }) => ({ document_id, quote, position })) }))
      setData(await api(path, { method: 'POST', body: { items: rows, revision: data.revision } }))
      setRemove(null)
      setEdit(null)
      setFilter('')
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  const move = (i, by) => {
    const next = [...items]
    next.splice(i + by, 0, ...next.splice(i, 1))
    save(next)
  }
  const term = filter.trim().toLowerCase()
  const rows = items.map((item, i) => ({ item, i })).filter(({ item }) =>
    [item.issue, item.witness, item.questions, item.next_step, ...item.evidence.map(r => r.quote)].some(v => v.toLowerCase().includes(term)))
  return <div className="col gap-12">
    <div className="row wrap between">
      <h3>Order of proof</h3>
      <div className="row wrap">
        {items.length > 0 && <button className="btn btn-sm" disabled={busy} onClick={() =>
          downloadFile(path, 'hearing-plan.docx', { download: true }).catch(e => toast(e.message, { error: true }))}>
          <Download />Full plan</button>}
        <button className="btn btn-primary btn-sm" disabled={busy || items.length >= 50} onClick={() => setEdit(items.length)}><Plus />Add issue</button>
      </div>
    </div>
    <p className="small muted">Practice only · Prepare questions and order the issues for the hearing. Linked quotations are retained in these notes even if a file is removed.</p>
    {data.editor && <p className="small muted">Revision {data.revision} · {data.editor} · {fmtDateTime(data.edited_at)} IST</p>}
    {!!items.length && <>
      <div className="notice small">{items.length} {items.length === 1 ? 'issue' : 'issues'} · {items.filter(unsupported).length} without a matching supporting passage</div>
      <input type="search" className="input" aria-label="Filter hearing plan" placeholder="Find a witness, issue or phrase" value={filter} onChange={e => setFilter(e.target.value)} />
      {!rows.length && <p>No matching issue</p>}
    </>}
    {rows.map(({ item, i }) => <article key={i} className="card card-pad col gap-12">
      <div className="row between wrap"><h3>{i + 1}. {item.issue}</h3>
        <div className="row">
          {!term && <>
            <button className="btn btn-sm btn-icon" disabled={busy || i === 0} aria-label="Move issue up" onClick={() => move(i, -1)}><ArrowUp /></button>
            <button className="btn btn-sm btn-icon" disabled={busy || i === items.length - 1} aria-label="Move issue down" onClick={() => move(i, 1)}><ArrowDown /></button>
          </>}
          <button className="btn btn-sm" disabled={busy} onClick={() => setEdit(i)}>Edit issue</button>
          <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => setRemove(i)}>Remove</button>
        </div>
      </div>
      {item.witness && <b className="small">Witness · {item.witness}</b>}
      {item.questions && <p className="small prewrap">{item.questions}</p>}
      <Passages files={files} rows={item.evidence} />
      {unsupported(item) && <p className="small muted">Check what will establish this issue.</p>}
      {item.next_step && <p className="small prewrap">{item.next_step}</p>}
      <div><button className="btn btn-sm" onClick={() => setTask(item)}>Assign follow-up</button></div>
    </article>)}
    {edit !== null && <IssueModal initial={items[edit]} files={files} path={path} close={() => setEdit(null)} busy={busy}
      onSave={item => { const next = [...items]; next[edit] = item; save(next) }} />}
    {remove !== null && <Confirm title="Remove issue?" message="This permanently removes this issue and its notes from the hearing plan." danger
      onConfirm={() => save(items.filter((_, i) => i !== remove))} onClose={() => setRemove(null)} />}
    {task && <TaskModal caseId={matter.id} caseTitle={matter.title} onSaved={reload} onClose={() => setTask(null)}
      initial={{ privateOnly: true, title: task.issue.slice(0, 200), description: task.next_step }} />}
  </div>
}
