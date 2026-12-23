import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowLeft, BookOpen, Download, ExternalLink, Plus, Search } from 'lucide-react'
import { Compare, References, Topics } from '../../components/LibraryTools'
import { SourcePicker, useSourceOptions } from '../../components/Workspace'
import { Confirm, Empty, ErrorState, Field, Modal, PageLoader, Tabs, useToast } from '../../components/ui'
import { useApi, useDebounced } from '../../lib/hooks'
import { useAuth } from '../../lib/auth'
import { api, downloadFile } from '../../lib/api'
import '../../styles/records.css'

function Publish({ onClose, onSave }) {
  const [kind, setKind] = useState('judgment')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const toast = useToast()
  const save = async e => {
    e.preventDefault()
    const source = Object.fromEntries(new FormData(e.currentTarget))
    submit([source])
  }
  const submit = async sources => {
    if (busy) return
    setBusy(true)
    try {
      const data = await api('/authorities/import', { method: 'POST', body: { sources } })
      if (!data.ids.length) { setError('The library already has these references. Use distinct citations for different editions.'); return }
      toast(`${data.ids.length} added · ${data.duplicates} duplicates skipped`)
      onSave(data.ids.length === 1 ? data.ids[0] : null)
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const batch = async e => {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    try {
      if (file.size > 7_000_000) throw new Error()
      const sources = JSON.parse(await file.text())
      if (!Array.isArray(sources)) throw new Error()
      await submit(sources)
    } catch { setError('Choose a JSON array of source records under 7 MB.') }
  }
  return <Modal wide title="Add published law" onClose={busy ? undefined : onClose} footer={<>
    <button className="btn" disabled={busy} onClick={onClose}>Cancel</button>
    <button className="btn btn-primary" type="submit" form="authority-form" disabled={busy}>Add to library</button>
  </>}>
    <p className="notice">Use only published material you can share with the entire practice. The library is indexed for search. Keep client documents in the case file.</p>
    <form id="authority-form" onSubmit={save} className="col gap-12">
      <div className="grid-2">
        <Field label="Source type"><select className="select" name="kind" value={kind} onChange={e => setKind(e.target.value)}>
          <option value="judgment">Judgment</option><option value="statute">Act or section</option>
        </select></Field>
        <Field label="Citation or unique reference"><input className="input" placeholder={kind === 'judgment' ? 'Year, reporter and number' : 'Act, year and section'} required name="citation" maxLength={180} /></Field>
      </div>
      <Field label="Title"><input className="input" name="title" required maxLength={250} /></Field>
      <Field label="Original publication URL"><input className="input" name="source_url" type="url" placeholder="https://" required maxLength={1500} /></Field>
      <div className="grid-2">
        <Field label="Jurisdiction"><input className="input" name="jurisdiction" required maxLength={100} /></Field>
        <Field label="Edition date"><input className="input" type="date" required name="as_of" /></Field>
      </div>
      <Field label="Recorded status"><select name="status" className="select" key={kind}>
        <option value="unchecked">Unchecked</option>
        {(kind === 'judgment' ? ['overruled'] : ['in force', 'amended', 'repealed']).map(v => <option key={v}>{v}</option>)}
      </select></Field>
      <Field label="Published text"><textarea name="body" required minLength={20} rows={6} maxLength={500000} className="textarea" /></Field>
    </form>
    <details className="small"><summary>Import multiple records</summary>
      <p>Choose a JSON array with up to 100 records. Each needs kind (judgment or statute), title, citation, jurisdiction, as_of (YYYY-MM-DD), source_url and body. Existing references are skipped.</p>
      <input type="file" aria-label="Import records" accept=".json" disabled={busy} onChange={batch} />
    </details>
    {error && <p className="error-text" role="alert">{error}</p>}
  </Modal>
}

function Reader({ id, onClose, onDelete, owner, open }) {
  const { data, error, reload } = useApi(`/authorities/${id}`)
  const [remove, setRemove] = useState(false)
  const [q, setQ] = useState('')
  const toast = useToast()
  const paragraphs = useMemo(() => (data?.body || '').split(/\n+/).filter(s => s.trim()), [data])
  const [section, setSection] = useState('')
  const headings = useMemo(() => {
    if (data?.kind !== 'statute') return []
    return paragraphs.flatMap((s, i) => /^\s*(?:(?:section|article)\s+\d+[a-z]*\b|\d+[a-z]*[.)]\s+|chapter\s+[ivx\d]+\b)/i.test(s)
      ? [{ i, title: s.slice(0, 110) }] : [])
  }, [data, paragraphs])
  const start = section === '' ? 0 : Number(section)
  const end = section === '' ? paragraphs.length : headings.find(h => h.i > start)?.i ?? paragraphs.length
  const results = paragraphs.map((s, i) => ({ s, i })).slice(start, end).filter(({ s }) => s.toLowerCase().includes(q.toLowerCase()))
  return <Modal wide title={data?.citation || 'Published text'} onClose={onClose}>
    {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <PageLoader /> : <>
      <h3>{data.title}</h3>
      <p className="small muted">{data.jurisdiction} · {data.as_of} · Status entered by practice · {data.status}</p>
      <div className="row wrap between"><a className="btn btn-sm" href={data.source_url} target="_blank" rel="noreferrer">Original publication <ExternalLink /></a>
        {owner && <button className="btn btn-ghost btn-sm" onClick={() => setRemove(true)}>Remove source</button>}</div>
      <References id={id} open={open} />
      {!!headings.length && <Field label="Jump to provision" hint="Headings detected in this edition. Check boundaries in the original.">
        <select className="select" value={section} onChange={e => { setSection(e.target.value); setQ('') }}>
          <option value="">Entire edition</option>{headings.map(h => <option value={h.i} key={h.i}>{h.title}</option>)}
        </select>
      </Field>}
      <Field label="Find a provision or phrase"><input className="input" type="search" value={q} onChange={e => setQ(e.target.value)} /></Field>
      <p className="small muted">{results.length} matching paragraphs · Numbered by line in this edition</p>
      <div className="record-reading">{results.map(({ s, i }) => <p key={i}><small>{i + 1}</small>{s}</p>)}</div>
      {remove && <Confirm title="Remove this edition?" danger message="This removes the text and its citation from the practice library for everyone." onClose={() => setRemove(false)} onConfirm={async () => {
        try { await api(`/authorities/${id}`, { method: 'DELETE' }); onDelete() } catch (e) { toast(e.message, { error: true }) }
      }} />}
    </>}
  </Modal>
}

function ClaimReview({ source }) {
  const [claim, setClaim] = useState(source.context)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = async () => {
    setBusy(true)
    setResult(null)
    setError('')
    try {
      setResult(await api('/authorities/' + source.match.id + '/assess', { method: 'POST', body: { claim } }))
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return <details className="small">
    <summary className="link">Check a proposition with AI</summary>
    <div className="col gap-12 mt-12">
      <Field label="Statement to compare" hint="Sends this statement and up to three extracts to the configured model. Remove identifying details before sending.">
        <textarea className="textarea" disabled={busy} maxLength={1000} value={claim} onChange={e => { setClaim(e.target.value); setResult(null) }} />
      </Field>
      <button className="btn btn-sm" disabled={busy || claim.trim().length < 8} onClick={run}>{busy ? 'Comparing…' : 'Compare passages'}</button>
      {error && <p role="alert">{error}</p>}
      {result && <div className="notice col gap-8" role="status">
        <b>{{ supports: 'Possible support', contradicts: 'Possible contradiction', unclear: 'Insufficient evidence', unavailable: 'Model unavailable' }[result.verdict]}</b>
        {result.quote && <p className="record-excerpt">{result.quote} · Character {result.offset + 1}</p>}
        <p>Review the full source and its current status. Selected extracts may omit important qualifications.</p>
        <details><summary>Selected extracts</summary>{result.excerpts.map(p => <p className="record-excerpt" key={p.offset}>{p.text}</p>)}</details>
      </div>}
    </div>
  </details>
}

function CitationCheck({ open }) {
  const options = useSourceOptions()
  const [sources, setSources] = useState([])
  const [report, setReport] = useState(null)
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const run = async download => {
    setBusy(true)
    try {
      if (download) await downloadFile('/research/check', 'citation-review.docx', { download: true }, sources[0])
      else setReport(await api('/research/check', { method: 'POST', body: sources[0] }))
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <div className="col gap-16">
    <div className="card card-pad col gap-12">
      <SourcePicker value={sources} onChange={next => { setSources(next); setReport(null) }} options={options} label="Brief or submission" />
      <p className="small muted">Recognizes common SCC, AIR, INSC, UK, Australian and US reporter formats. Write other library references as [[reference]]. Use one citation and one double-quoted passage per line for wording checks.</p>
      <div className="row wrap">
        <button className="btn btn-primary" disabled={busy || !sources.length} onClick={() => run(false)}>{busy && <span className="spinner" />}Check citations</button>
        {report && <button className="btn" disabled={busy} onClick={() => run(true)}><Download />Recheck & export Word</button>}
      </div>
    </div>
    {report && <CitationResult report={report} open={open} />}
    <Link className="link small" to="/lawyer/review?tool=citations">Run a background check and save the report in Review</Link>
  </div>
}

export function CitationResult({ report, open }) {
  const [filter, setFilter] = useState('')
  const [priority, setPriority] = useState(false)
  const rank = ['Check authority status', 'Check wording', 'Unresolved', 'Review context', 'Quote matched']
  const rows = report.references.filter(r => !filter || r.attention === filter)
  if (priority) rows.sort((a,b) => rank.indexOf(a.attention) - rank.indexOf(b.attention))
  return <div className="col gap-16">
      <div className="notice col gap-4"><b>{report.summary.references} recognized · {report.summary.unresolved} unresolved</b>{report.notice}</div>
      <div className="row between wrap">
        <select className="select" style={{ maxWidth: 300 }} aria-label="Filter references" value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="">All references</option>{rank.map(k => <option key={k} value={k}>{k} · {report.references.filter(r => r.attention === k).length}</option>)}
        </select>
        <label className="check small"><input type="checkbox" checked={priority} onChange={e => setPriority(e.target.checked)} />Show status and wording issues first</label>
      </div>
      {rows.map((r, i) => <article className="card card-pad col gap-12" key={JSON.stringify([i, r.context, r.match?.id])}>
        <div className="row wrap between"><h3>{r.citation}</h3><span className="badge">{r.quote_result || 'Unresolved'}</span></div>
        <p className="tiny muted">Submission · Line {r.line} · {r.attention}</p><p>{r.context}</p>
        {r.match && <>
          <div className="tiny muted">Library extract · {r.match.status} · {r.match.as_of}</div>
          <p className="record-excerpt">{r.excerpt}</p>
          <ClaimReview source={r} />
          <button className="btn btn-sm" onClick={() => open(r.match.id)}>Read {r.match.title}</button>
        </>}
      </article>)}
  </div>
}

export default function Authorities() {
  const { isOwner } = useAuth()
  const [params, setParams] = useSearchParams()
  const [tab, setTab] = useState('browse')
  const [adding, setAdding] = useState(false)
  const [filters, setFilters] = useState({ q: '', jurisdiction: '', kind: '', offset: 0 })
  const change = patch => setFilters({ ...filters, offset: 0, ...patch })
  const query = useDebounced(filters)
  const { data, loading, error, reload } = useApi('/authorities', { query })
  const open = id => setParams(id ? { id } : {})
  const refresh = id => { setAdding(false); open(id); reload() }
  return <div className="page wide record-page">
    <Link className="row link small" to="/lawyer/research"><ArrowLeft size={15} />Research</Link>
    <div className="page-head"><div><h1>Authority library</h1><p>Search published editions collected by your practice and compare them with your submissions.</p></div>
      {isOwner && <button className="btn btn-primary" onClick={() => setAdding(true)}><Plus />Add source</button>}</div>
    <Tabs value={tab} onChange={setTab} tabs={[{ value: 'browse', label: 'Published law' }, { value: 'check', label: 'Citation check' },
      { value: 'compare', label: 'Compare' }, { value: 'topics', label: 'Saved topics' }]} />
    {tab === 'topics' && <Topics search={q => { change({ q, jurisdiction: '', kind: '' }); setTab('browse') }} />}
    {tab === 'compare' && <Compare open={open} />}
    {tab === 'check' && <CitationCheck open={open} />}
    {tab === 'browse' && <div className="card card-pad col gap-16">
      <div className="record-filters">
        <div className="input-icon"><Search /><input aria-label="Search library" type="search" className="input" maxLength={300} placeholder="Citation, title or keywords" value={filters.q} onChange={e => change({ q: e.target.value })} /></div>
        <select className="select" aria-label="Source type" value={filters.kind} onChange={e => change({ kind: e.target.value })}><option value="">All sources</option><option value="judgment">Judgments</option><option value="statute">Acts and sections</option></select>
        <input aria-label="Filter jurisdiction" className="input" maxLength={100} placeholder="Jurisdiction" value={filters.jurisdiction} onChange={e => change({ jurisdiction: e.target.value })} />
      </div>
      {error ? <ErrorState error={error} onRetry={reload} /> : loading ? <PageLoader /> : !data?.items.length
        ? <Empty icon={BookOpen} title="No sources to display">Review your filters or {isOwner ? 'add a published judgment or section.' : 'ask the practice owner to add a source.'}</Empty>
        : <div className="list">{data.items.map(s => <button key={s.id} className="record-entry" onClick={() => open(s.id)}>
          <strong>{s.title}</strong><span className="small muted">{s.citation} · {s.jurisdiction} · {s.as_of} · {s.status}</span>
        </button>)}</div>}
      <div className="row wrap between">
        <div className="row wrap small"><a className="link" href="https://www.indiacode.nic.in/" target="_blank" rel="noreferrer">India Code ↗</a>
          <a className="link" href="https://judgments.ecourts.gov.in/" target="_blank" rel="noreferrer">eCourts judgments ↗</a></div>
        {(data?.more || filters.offset > 0) && <div className="row">
          <button className="btn btn-sm" disabled={!filters.offset || loading} onClick={() => change({ offset: filters.offset-25 })}>Previous</button>
          <button className="btn btn-sm" disabled={!data?.more || loading} onClick={() => change({ offset: filters.offset+25 })}>Next</button>
        </div>}
      </div>
    </div>}
    {adding && <Publish onSave={refresh} onClose={() => setAdding(false)} />}
    {params.get('id') && <Reader open={open} key={params.get('id')} id={params.get('id')} onClose={() => open(null)} onDelete={() => refresh(null)} owner={isOwner} />}
  </div>
}
