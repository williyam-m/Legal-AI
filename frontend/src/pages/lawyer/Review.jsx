/* Document review: playbook review, table review across documents, version comparison with redlines,
   translation and case chronologies. Every finding points back to the clause or passage it comes from. */
import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft, BookOpenCheck, CalendarClock, Check, Download, GitCompareArrows, Languages, ListChecks, PenLine, Plus, Quote,
  RotateCcw, ShieldCheck, SquarePen, Table2, Trash2, X,
} from 'lucide-react'
import { Confirm, Empty, ErrorState, Field, Modal, PageLoader, Segmented, Tabs, useToast } from '../../components/ui'
import { CitationResult } from './Authorities'
import { TemplateShelf } from '../../components/PracticeTools'
import { MatterPicker, Redline, RiskBadge, SourcePicker, StatusPill, useMatters, useSourceOptions } from '../../components/Workspace'
import { api, downloadFile } from '../../lib/api'
import { fmtDate, timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import '../../styles/records.css'
import { useEvent } from '../../lib/realtime'

const TOOLS = [
  { key: 'review', label: 'Playbook review', icon: ShieldCheck, text: 'Check an agreement clause by clause against your standard positions.' },
  { key: 'table', label: 'Table review', icon: Table2, text: 'Pull the same details out of many documents into one table.' },
  { key: 'compare', label: 'Compare versions', icon: GitCompareArrows, text: 'See every change between two versions, with a redline.' },
  { key: 'translate', label: 'Translate', icon: Languages, text: 'Translate a document paragraph by paragraph, side by side.' },
  { key: 'citations', label: 'Citation check', icon: BookOpenCheck, text: 'Match quotations and references to the practice library. Save a report for the team.' },
  { key: 'chronology', label: 'Chronology', icon: CalendarClock, text: "Build a dated list of events from a case's documents and hearings." },
]
const TOOL_BY_KEY = Object.fromEntries(TOOLS.map((t) => [t.key, t]))

/* ================================================================ hub */
export function ReviewPage() {
  const [params] = useSearchParams()
  const [tab, setTab] = useState(params.get('tool') ? 'new' : 'recent')
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Review</h1><p>Review agreements, compare versions, build tables and chronologies - every point linked to the text it comes from.</p></div>
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'recent', label: 'Recent' }, { value: 'new', label: 'New review' }, { value: 'consistency', label: 'Consistency' }, { value: 'playbooks', label: 'Playbooks' }]} />
      <div className="mt-24">
        {tab === 'recent' && <RecentAnalyses onNew={() => setTab('new')} />}
        {tab === 'new' && <NewAnalysis />}
        {tab === 'consistency' && <Consistency />}
        {tab === 'playbooks' && <Playbooks />}
      </div>
    </div>
  )
}

function Consistency() {
  const options = useSourceOptions()
  const [sources, setSources] = useState([])
  const [report, setReport] = useState(null)
  const [filter, setFilter] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const check = async download => {
    if (busy) return
    setBusy(true)
    try {
      const path = '/review/consistency'
      if (download) await downloadFile(path, 'consistency-review.docx', { download: true }, { sources })
      else {
        setReport(await api(path, { method: 'POST', body: { sources } }))
        setFilter('')
      }
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  const rows = report?.findings.filter(r => !filter || r.kind === filter) || []
  return <section className="record-page col gap-16">
    <div className="card card-pad col gap-12">
      <h3>Check agreement consistency</h3>
      <p className="small muted">Find missing clause numbers and check quoted terms. Add related documents to compare definition wording. This check runs without a language model.</p>
      <div inert={busy}>
        <SourcePicker max={5} label="Agreements and schedules" options={options} value={sources}
          onChange={next => { setReport(null); setSources(next) }} />
      </div>
      <div className="row wrap">
        <button className="btn btn-primary" disabled={!sources.length || busy} onClick={() => check(false)}>Check consistency</button>
        {report && <button className="btn" disabled={busy} onClick={() => check(true)}><Download />Recheck & export Word</button>}
      </div>
    </div>
    {report && <>
      <div className="notice col gap-8 small">
        {report.documents.map(d => <div key={d.name}><b>{d.name}</b> · Clause numbers {d.headings} · Defined terms {d.terms} · References {d.references}
          {d.at_limit && <b> · Scanned the first 120,000 characters</b>}</div>)}
        <p>{report.notice}</p>
        {report.limited && <b>Showing the first 120 findings.</b>}
      </div>
      <div className="row between wrap">
        <b>Items to review · {rows.length}</b>
        <select className="select" style={{ maxWidth: 330 }} value={filter} aria-label="Filter findings" onChange={e => setFilter(e.target.value)}>
          <option value="">All findings</option>
          {[...new Set(report.findings.map(r => r.kind))].map(kind => <option key={kind}>{kind}</option>)}
        </select>
      </div>
      {rows.map((row, i) => <article className="card card-pad col gap-12" key={i}>
        <h3>{row.kind} · {row.label}</h3>
        {[row.source, row.other].filter(Boolean).map((s, j) => <div key={j} className="col gap-4">
          <b className="small">{s.name} · Line {s.line}</b>
          <p className="record-excerpt small">{s.excerpt}</p>
        </div>)}
      </article>)}
    </>}
  </section>
}

function RecentAnalyses({ onNew }) {
  const [kind, setKind] = useState('')
  const [search, setSearch] = useState('')
  const { data, error, loading, reload } = useApi('/analyses', { query: { kind: kind || undefined } })
  useEvent('analysis.updated', () => reload())
  const results = data?.filter(a => [a.title, a.case_title].join(' ').toLowerCase().includes(search.trim().toLowerCase()))
  return (
    <div className="col gap-16">
      <input className="input" type="search" aria-label="Search recent reviews" placeholder="Search recent reviews by title or case" value={search} onChange={e => setSearch(e.target.value)} />
      <div className="chips">
        <button className={`chip ${kind === '' ? 'on' : ''}`} onClick={() => setKind('')}>All</button>
        {TOOLS.map((t) => <button key={t.key} className={`chip ${kind === t.key ? 'on' : ''}`} onClick={() => setKind(t.key)}>{t.label}</button>)}
      </div>
      {loading ? <PageLoader /> : error ? <ErrorState error={error} onRetry={reload} /> : data.length === 0 ? (
        <div className="card"><Empty icon={ShieldCheck} title="Nothing reviewed yet" action={<button className="btn btn-primary" onClick={onNew}><Plus />New review</button>}>
          Upload agreements or case papers to a case, then review them here.
        </Empty></div>
      ) : (
        <div className="card list">
          {!results.length && <p className="card-pad muted">No matching reviews.</p>}
          {results.map((a) => {
            const Icon = TOOL_BY_KEY[a.kind]?.icon || ShieldCheck
            return (
              <Link key={a.id} to={`/lawyer/review/${a.id}`} className="list-item clickable">
                <span className="doc-icon"><Icon size={15} /></span>
                <div className="grow"><b className="ellipsis">{a.title}</b><div className="small muted ellipsis">{a.kind_label}{a.case_title ? ` · ${a.case_title}` : ''} · {timeAgo(a.created_at)}</div></div>
                {a.status === 'ready' && <SummaryChips a={a} />}
                <StatusPill status={a.status} label={{ processing: 'Working…', ready: 'Ready', failed: 'Failed' }[a.status]} />
              </Link>
            )
          })}
        </div>
      )}
    </div>
  )
}

function SummaryChips({ a }) {
  const s = a.summary || {}
  if (a.kind === 'review') return <span className="tiny muted nowrap">{s.high || 0} high · {s.medium || 0} medium</span>
  if (a.kind === 'citations') return <span className="tiny muted">{s.references} references · {s.unresolved} unresolved</span>
  if (a.kind === 'table') return <span className="tiny muted nowrap">{s.documents} docs · {s.filled}/{s.cells} filled</span>
  if (a.kind === 'compare') return <span className="tiny muted nowrap">{s.substantive || 0} substantive changes</span>
  if (a.kind === 'translate') return <span className="tiny muted nowrap">{s.paragraphs} paragraphs</span>
  if (a.kind === 'chronology') return <span className="tiny muted nowrap">{s.events} events</span>
  return null
}

/* ================================================================ new */
function NewAnalysis() {
  const toast = useToast()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const matters = useMatters()
  const { data: presets } = useApi('/review/presets')
  const [tool, setTool] = useState(params.get('tool') || 'review')
  const [matter, setMatter] = useState({ case_id: params.get('case') || null })
  const options = useSourceOptions(matter.case_id)
  const [sources, setSources] = useState([])
  const [playbook, setPlaybook] = useState('commercial_india')
  const [preset, setPreset] = useState('commercial')
  const [columns, setColumns] = useState([])
  const [newCol, setNewCol] = useState('')
  const [target, setTarget] = useState('ta')
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)

  // Ignore a late deep-link response once the user changes matter or picks a source.
  useEffect(() => {
    const draftId = params.get('draft')
    const fileId = params.get('document')
    if ((!draftId && !fileId) || matter.case_id !== params.get('case')) return
    let live = true
    const type = fileId ? 'document' : 'draft'
    api(`/${type}s/${fileId || draftId}`).then(d => {
      if (!live) return
      if (matter.case_id && d.case_id !== matter.case_id) return toast('Choose a source from this case.', { error: true })
      const name = fileId ? d.name : `${d.title} (v${d.version})`
      setSources(prev => prev.length ? prev : [{ type, id: d.id, name }])
    }).catch(e => { if (live) toast(e.message, { error: true }) })
    return () => { live = false }
  }, [matter.case_id, params, toast])
  useEffect(() => {
    if (!presets) return
    const p = presets.table_presets.find((x) => x.key === preset)
    if (p) setColumns(p.columns)
  }, [presets, preset])

  const max = tool === 'table' ? 15 : tool === 'compare' ? 2 : 1
  const switchTool = (k) => { setTool(k); setSources((s) => s.slice(0, k === 'table' ? 15 : k === 'compare' ? 2 : 1)) }
  const canRun = tool === 'chronology' ? !!matter.case_id : tool === 'compare' ? sources.length === 2 : sources.length >= 1
  const run = async () => {
    setBusy(true)
    const pb = presets?.playbooks.find((p) => (p.key || p.id) === playbook)
    try {
      const a = await api('/analyses', {
        method: 'POST',
        body: {
          kind: tool, title: title.trim() || undefined, case_id: matter.case_id || undefined,
          sources: tool === 'chronology' ? [] : sources.map((s) => (s.type === 'text' ? { type: 'text', text: s.text, name: s.name } : { type: s.type, id: s.id })),
          playbook_key: tool === 'review' && pb?.builtin ? pb.key : undefined,
          playbook_id: tool === 'review' && pb && !pb.builtin ? pb.id : undefined,
          columns: tool === 'table' ? columns : undefined,
          target_language: tool === 'translate' ? target : undefined,
        },
      })
      navigate(`/lawyer/review/${a.id}`)
    } catch (e) { toast(e.message, { error: true }); setBusy(false) }
  }

  return (
    <div className="col gap-16" style={{ maxWidth: 980 }}>
      <div className="tool-grid">
        {TOOLS.map((t) => (
          <button key={t.key} type="button" className={`tool ${tool === t.key ? 'on' : ''}`} onClick={() => switchTool(t.key)}>
            <t.icon /><b className="small">{t.label}</b><span className="tiny muted">{t.text}</span>
          </button>
        ))}
      </div>
      <div className="card card-pad col gap-12">
        <MatterPicker value={matter} onChange={(v) => { setMatter({ case_id: v.case_id }); setSources((s) => s.filter((x) => x.type === 'text')) }}
          matters={matters} allowClient={false} optional={tool !== 'chronology'} caseLabel={tool === 'chronology' ? 'Case' : 'Case (narrows the documents shown)'} />
        {tool === 'chronology' ? (
          <p className="small muted">Dates are read from every readable document in the case and combined with its filing date and hearings. Each event links to the sentence it was taken from.</p>
        ) : (
          <SourcePicker value={sources} onChange={setSources} options={options} max={max}
            label={tool === 'compare' ? 'Original, then revised version' : tool === 'table' ? 'Documents' : 'Document'} />
        )}
      </div>

      {tool === 'citations' && <p className="notice small">Use one citation and one double-quoted passage per line. Put custom references in double square brackets. Checks cover up to 100 recognized references in the first 120,000 characters. Reruns check the saved input against the latest practice library.</p>}
      {tool === 'review' && presets && (
        <div className="card card-pad col gap-12">
          <Field label="Playbook">
            <select className="select" value={playbook} onChange={(e) => setPlaybook(e.target.value)}>
              {presets.playbooks.map((p) => <option key={p.key || p.id} value={p.key || p.id}>{p.name}{p.builtin ? '' : ' (yours)'} - {p.rules.length} points</option>)}
            </select>
          </Field>
          <p className="small muted">{presets.playbooks.find((p) => (p.key || p.id) === playbook)?.description}</p>
        </div>
      )}
      {tool === 'table' && presets && (
        <div className="card card-pad col gap-12">
          <TemplateShelf kind="table" title="Practice tables" value={{ columns }} disabled={!columns.length} onChoose={t => setColumns(t.columns)} />
          <div className="row between wrap"><span className="label">Columns</span>
            <div className="chips">{presets.table_presets.map((p) => <button key={p.key} type="button" className={`chip ${preset === p.key ? 'on' : ''}`} onClick={() => setPreset(p.key)}>{p.label}</button>)}</div>
          </div>
          <div className="chips">
            {columns.map((c) => <span key={c} className="chip on">{c}<button type="button" className="chip-x" onClick={() => setColumns(columns.filter((x) => x !== c))} aria-label={`Remove ${c}`}><X size={12} /></button></span>)}
          </div>
          <form className="row" onSubmit={(e) => { e.preventDefault(); const c = newCol.trim(); if (c && !columns.includes(c) && columns.length < 10) { setColumns([...columns, c]); setNewCol('') } }}>
            <input className="input" maxLength={80} placeholder="Add a column, e.g. Arbitration seat" value={newCol} onChange={(e) => setNewCol(e.target.value)} />
            <button className="btn" disabled={!newCol.trim() || columns.length >= 10}><Plus />Add</button>
          </form>
        </div>
      )}
      {tool === 'translate' && presets && (
        <div className="card card-pad">
          <Field label="Translate into">
            <select className="select" style={{ maxWidth: 260 }} value={target} onChange={(e) => setTarget(e.target.value)}>
              {presets.languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
            </select>
          </Field>
        </div>
      )}
      <div className="card card-pad"><Field label="Title (optional)"><input className="input" maxLength={240} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Named automatically if left blank" /></Field></div>
      <div className="row between">
        <span className="small muted">Runs in the background - you'll be notified when it's ready.</span>
        <button className="btn btn-primary" disabled={!canRun || busy || (tool === 'table' && !columns.length)} onClick={run}>{busy && <span className="spinner" />}Start</button>
      </div>
    </div>
  )
}

/* ================================================================ result */
export function AnalysisView() {
  const { analysisId } = useParams()
  const toast = useToast()
  const navigate = useNavigate()
  const { data: a, error, loading, reload, setData } = useApi(`/analyses/${analysisId}`)
  const [confirm, setConfirm] = useState(false)
  useEvent('analysis.updated', (e) => { if (e.id === analysisId) reload() })
  useEffect(() => {
    if (a?.status !== 'processing') return
    const timer = setTimeout(() => reload(), 5000)
    return () => clearTimeout(timer)
  }, [a, reload])
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const Icon = TOOL_BY_KEY[a.kind]?.icon || ShieldCheck
  const rerun = async () => { try { setData(await api(`/analyses/${a.id}/rerun`, { method: 'POST' })) } catch (e) { toast(e.message, { error: true }) } }
  return (
    <div className="page wide" style={{ maxWidth: 1400 }}>
      <Link to="/lawyer/review" className="btn btn-ghost btn-sm mb-16"><ArrowLeft />Review</Link>
      <div className="page-head">
        <div>
          <div className="row gap-8 wrap"><Icon size={20} /><h1 style={{ fontSize: 22 }}>{a.title}</h1></div>
          <p>{a.kind_label}{a.case_title ? ` · ${a.case_title}` : ''}{a.params?.playbook_name ? ` · ${a.params.playbook_name}` : ''} · {fmtDate(a.created_at)}</p>
        </div>
        <div className="row wrap">
          {a.status !== 'processing' && <button className="btn" onClick={rerun}><RotateCcw />Run again</button>}
          {a.status === 'ready' && <button className="btn" onClick={() => downloadFile(`/analyses/${a.id}/export`, a.title).catch((e) => toast(e.message, { error: true }))}><Download />{a.kind === 'table' ? 'CSV' : 'Word'}</button>}
          <button className="btn btn-ghost btn-icon" onClick={() => setConfirm(true)} aria-label="Delete"><Trash2 /></button>
        </div>
      </div>
      {a.status === 'processing' && <div className="card card-pad row gap-12"><span className="spinner" /><div><b>Working on it…</b><div className="small muted">Larger documents take a minute or two. You can leave this page - you'll get a notification.</div></div></div>}
      {a.status === 'failed' && <div className="notice strong">{a.error || 'This could not be completed.'}</div>}
      {a.status === 'ready' && a.kind === 'review' && <ReviewResult a={a} setData={setData} />}
      {a.status === 'ready' && a.kind === 'citations' && <CitationResult report={a.result} open={id => navigate('/lawyer/authorities?id=' + id)} />}
      {a.status === 'ready' && a.kind === 'table' && <TableResult a={a} />}
      {a.status === 'ready' && a.kind === 'compare' && <CompareResult a={a} />}
      {a.status === 'ready' && a.kind === 'translate' && <TranslateResult a={a} />}
      {a.status === 'ready' && a.kind === 'chronology' && <ChronologyResult a={a} />}
      {confirm && <Confirm danger title="Delete this?" confirmLabel="Delete" message="The result will be removed. Your documents and drafts are not affected." onClose={() => setConfirm(false)}
        onConfirm={async () => { await api(`/analyses/${a.id}`, { method: 'DELETE' }); navigate('/lawyer/review') }} />}
    </div>
  )
}

/* ---------------------------------------------------------------- playbook review */
const STATUS_TEXT = { matches: 'In line', deviates: 'Deviates', missing: 'Missing', not_addressed: 'Not addressed', review: 'Check' }

function ReviewResult({ a, setData }) {
  const toast = useToast()
  const r = a.result
  const [focus, setFocus] = useState(null)
  const [filter, setFilter] = useState('open')
  const [editing, setEditing] = useState(null) // { index, text }
  const isDraft = r.source?.type === 'draft'
  const shown = r.findings.map((f, i) => ({ ...f, i })).filter((f) => (filter === 'all' ? true : filter === 'open' ? f.state === 'open' : f.state !== 'open'))
  const setState = async (i, state) => {
    try {
      const f = await api(`/analyses/${a.id}/findings/${i}`, { method: 'POST', body: { state } })
      const findings = r.findings.slice(); findings[i] = f
      setData({ ...a, result: { ...r, findings } })
    } catch (e) { toast(e.message, { error: true }) }
  }
  const apply = async (i, text) => {
    try {
      const res = await api(`/analyses/${a.id}/findings/${i}/apply`, { method: 'POST', body: { text: text || undefined } })
      const findings = r.findings.slice(); findings[i] = { ...findings[i], state: 'resolved' }
      setData({ ...a, result: { ...r, findings } })
      setEditing(null)
      toast(`Applied to the draft (now v${res.version})`)
    } catch (e) { toast(e.message, { error: true }) }
  }
  const showClause = (ref) => {
    setFocus(ref)
    document.getElementById(`clause-${ref}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  const s = r.summary
  return (
    <div className="col gap-16">
      <div className="grid-4">
        <div className="stat"><span className="lbl">High risk</span><span className="num">{s.high}</span></div>
        <div className="stat"><span className="lbl">Medium risk</span><span className="num">{s.medium}</span></div>
        <div className="stat"><span className="lbl">Missing</span><span className="num">{s.missing}</span></div>
        <div className="stat"><span className="lbl">In line</span><span className="num">{s.matches}</span></div>
      </div>
      {r.by === 'rules' && <div className="notice">The review assistant wasn't available, so clauses were matched to your playbook by keywords only. Run again later for a full review.</div>}
      <div className="ws-grid" style={{ gridTemplateColumns: 'minmax(0, 1.1fr) minmax(0, 1fr)' }}>
        <div className="card">
          <div className="card-head"><h3>Findings</h3><Segmented value={filter} onChange={setFilter} options={[{ value: 'open', label: 'Open' }, { value: 'done', label: 'Done' }, { value: 'all', label: 'All' }]} /></div>
          {shown.length === 0 && <Empty icon={Check} title={filter === 'open' ? 'Everything handled' : 'Nothing here'} />}
          {shown.map((f) => (
            <div key={f.i} className={`finding ${f.state !== 'open' ? 'done' : ''}`}>
              <div className="row wrap gap-8">
                <RiskBadge risk={f.risk} /><b className="grow">{f.topic}</b>
                <span className="badge badge-soft">{STATUS_TEXT[f.status] || f.status}</span>
                {f.clause_ref && <button className="btn btn-ghost btn-sm" onClick={() => showClause(f.clause_ref)}>Clause {f.clause_ref}</button>}
              </div>
              <div className="small">{f.finding}</div>
              {f.quote && <div className="quote"><Quote size={11} style={{ display: 'inline', marginRight: 4 }} />{f.quote}<span className="tiny muted"> - verified in the document</span></div>}
              <details><summary className="tiny muted" style={{ cursor: 'pointer' }}>Your position</summary><div className="small muted mt-4">{f.position}</div></details>
              {f.suggestion && f.status !== 'matches' && (
                editing?.index === f.i ? (
                  <div className="col gap-8">
                    <textarea className="textarea" rows={5} value={editing.text} onChange={(e) => setEditing({ ...editing, text: e.target.value })} />
                    <div className="row"><button className="btn btn-sm" onClick={() => setEditing(null)}>Cancel</button><button className="btn btn-sm btn-primary" onClick={() => apply(f.i, editing.text)}>Apply to draft</button></div>
                  </div>
                ) : <div className="suggest"><div className="tiny muted mb-8">Suggested wording</div>{f.suggestion}</div>
              )}
              {f.state === 'open' ? (
                <div className="row wrap">
                  {isDraft && f.suggestion && f.status !== 'matches' && editing?.index !== f.i && (
                    <>
                      <button className="btn btn-sm btn-primary" onClick={() => apply(f.i)}><PenLine />Apply to draft</button>
                      <button className="btn btn-sm" onClick={() => setEditing({ index: f.i, text: f.suggestion })}><SquarePen />Edit first</button>
                    </>
                  )}
                  {!isDraft && f.suggestion && <button className="btn btn-sm" onClick={() => navigator.clipboard?.writeText(f.suggestion).then(() => toast('Copied'))}>Copy wording</button>}
                  <button className="btn btn-sm" onClick={() => setState(f.i, 'accepted')}><Check />Accept risk</button>
                  <button className="btn btn-sm btn-ghost" onClick={() => setState(f.i, 'dismissed')}>Dismiss</button>
                </div>
              ) : (
                <div className="row"><span className="tiny muted">{{ accepted: 'Accepted', resolved: 'Resolved', dismissed: 'Dismissed' }[f.state]}</span><button className="btn btn-ghost btn-sm" onClick={() => setState(f.i, 'open')}>Reopen</button></div>
              )}
            </div>
          ))}
        </div>
        <div className="card ws-side" style={{ padding: 12 }}>
          <div className="row between" style={{ padding: '4px 4px 8px' }}><b className="small">{r.document}</b>{isDraft && <Link className="btn btn-ghost btn-sm" to={`/lawyer/drafts/${r.source.id}`}>Open draft</Link>}</div>
          {r.clauses.map((c) => (
            <div key={c.ref} id={`clause-${c.ref}`} className={`clause ${focus === c.ref ? 'hl' : ''}`}><span className="ref">{c.ref}</span>{c.text}</div>
          ))}
        </div>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- table review */
function TableResult({ a }) {
  const r = a.result
  const [cell, setCell] = useState(null)
  const [filter, setFilter] = useState('')
  const [q, setQ] = useState('')
  const [sort, setSort] = useState('')
  const toast = useToast()
  const rows = r.rows.filter(row => {
    const cells = Object.values(row.cells)
    return (!filter || cells.some(c => c.status === filter)) && [row.document, ...cells.map(c => c.value)].join(' ').toLowerCase().includes(q.trim().toLowerCase())
  })
  if (sort) rows.sort((a, b) => (a.cells[sort]?.value || '').localeCompare(b.cells[sort]?.value || '', 'en-IN', { numeric: true }))
  const exportVisible = () => downloadFile('/analyses/' + a.id + '/workbook', 'table-review.xlsx', null, {
    rows: rows.map(row => r.rows.indexOf(row)), completed_at: a.completed_at,
  }).catch(e => toast(e.message, { error: true }))
  return (
    <div className="col gap-16">
      <p className="small muted">{r.summary.filled} of {r.summary.cells} cells filled · {r.summary.verified} with a matching source excerpt (✓). Check that the excerpt supports the answer.</p>
      <div className="grid-3">
        <Field label="Search rows"><input className="input" value={q} onChange={e => setQ(e.target.value)} /></Field>
        <Field label="Show rows with"><select className="select" value={filter} onChange={e => setFilter(e.target.value)}>
          <option value="">All answers</option><option value="unverified">Unmatched quotes</option>
          <option value="not_found">Missing answers</option><option value="verified">Matched quotes</option>
          <option value="unavailable">Extraction failed</option>
        </select></Field>
        <Field label="Sort by"><select className="select" value={sort} onChange={e => setSort(e.target.value)}>
          <option value="">Document order</option>{r.columns.map(c => <option key={c}>{c}</option>)}
        </select></Field>
      </div>
      <div className="row between wrap small">
        <span>{rows.length} of {r.rows.length} documents · Excel includes answers, sources and column coverage</span>
        <button className="btn" disabled={!rows.length} onClick={exportVisible}><Download />Visible rows to Excel</button>
        <button className="btn" onClick={() => downloadFile('/analyses/' + a.id + '/export', 'sources.csv', { evidence: true }).catch(e => toast(e.message, { error: true }))}><Download />All answers and sources CSV</button>
      </div>
      <div className="card table-wrap" style={{ maxHeight: '70vh' }}>
        <table className="grid-table">
          <thead><tr><th>Document</th>{r.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>
            {rows.map((row, ri) => (
              <tr key={ri}>
                <td>{row.source?.type === 'draft' ? <Link className="link" to={`/lawyer/drafts/${row.source.id}`}>{row.document}</Link> : row.document}</td>
                {r.columns.map((c) => {
                  const v = row.cells[c] || { value: '', status: 'not_found' }
                  return (
                    <td key={c} className={`cell ${v.status}`} onClick={() => setCell({ doc: row.document, col: c, ...v })}>
                      {v.status === 'unavailable' ? 'Extraction failed' : v.value || 'No answer found'}{v.status === 'verified' && <span className="cell-mark" title="Supporting quote matched">✓</span>}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {cell && (
        <Modal title={`${cell.col} · ${cell.doc}`} onClose={() => setCell(null)} footer={<button className="btn btn-primary" onClick={() => setCell(null)}>Close</button>}>
          <p>{cell.status === 'unavailable' ? 'Extraction failed. Check the source or rerun the review.' : cell.value || 'No answer found in the reviewed excerpts.'}</p>
          {cell.quote ? <div className="cite-quote">“{cell.quote}”{cell.ref && <span className="tiny muted"> - {cell.ref}</span>}</div>
            : cell.value ? <div className="notice">The supporting words couldn't be matched exactly in the document. Check this one yourself.</div> : null}
        </Modal>
      )}
    </div>
  )
}

/* ---------------------------------------------------------------- compare */
function CompareResult({ a }) {
  const toast = useToast()
  const r = a.result
  const [view, setView] = useState('changes')
  const [onlySub, setOnlySub] = useState(true)
  const changes = r.changes.filter((c) => !onlySub || c.nature === 'substantive')
  const byCategory = useMemo(() => {
    const m = {}
    for (const c of changes) (m[c.category] = m[c.category] || []).push(c)
    return Object.entries(m)
  }, [changes])
  const s = r.summary
  return (
    <div className="col gap-16">
      <div className="card card-pad row between wrap">
        <div className="grow"><b>Continue in Word</b>
          <p className="small muted">Accept or reject edits in a fresh copy of the extracted text. Check formatting and OCR against the originals.</p></div>
        <button className="btn" onClick={() => downloadFile('/analyses/' + a.id + '/export', 'tracked.docx', { tracked: true })
          .catch(e => toast(e.message, { error: true }))}><Download />Tracked changes</button>
      </div>
      <div className="grid-4">
        <div className="stat"><span className="lbl">Substantive</span><span className="num">{s.substantive}</span></div>
        <div className="stat"><span className="lbl">Modified clauses</span><span className="num">{s.modified}</span></div>
        <div className="stat"><span className="lbl">Added</span><span className="num">{s.added}</span></div>
        <div className="stat"><span className="lbl">Removed</span><span className="num">{s.removed}</span></div>
      </div>
      <div className="row between wrap">
        <span className="small muted">{r.labels[0]} → {r.labels[1]}</span>
        <div className="row">
          {view === 'changes' && <label className="check row gap-8 small"><input type="checkbox" checked={onlySub} onChange={(e) => setOnlySub(e.target.checked)} />Hide wording-only changes</label>}
          <Segmented value={view} onChange={setView} options={[{ value: 'changes', label: 'Changes' }, { value: 'document', label: 'Full redline' }]} />
        </div>
      </div>
      {view === 'changes' ? (
        changes.length === 0 ? <div className="card"><Empty icon={Check} title="No substantive changes">{s.total ? 'Only wording or formatting changed.' : 'The two versions are the same.'}</Empty></div> : (
          byCategory.map(([cat, items]) => (
            <div key={cat} className="card">
              <div className="card-head"><h3>{cat}</h3><span className="badge">{items.length}</span></div>
              {items.map((c) => (
                <div key={c.id} className={`change ${c.nature}`}>
                  <div className="row wrap gap-8"><span className="badge">{c.ref}{c.heading ? ` · ${c.heading}` : ''}</span><span className="badge badge-soft">{c.kind}</span>{c.nature === 'cosmetic' && <span className="tiny muted">wording only</span>}</div>
                  <div className="small strong">{c.summary}</div>
                  {c.explanation && <div className="small muted">{c.explanation}</div>}
                  <div className="small" style={{ lineHeight: 1.65 }}><Redline segments={c.segments} /></div>
                </div>
              ))}
            </div>
          ))
        )
      ) : (
        <div className="doc-paper">
          {r.blocks.map((b, i) => (
            <p key={i} style={{ margin: '0 0 12px' }}>{b.type === 'equal' ? b.text : <Redline segments={b.segments} />}</p>
          ))}
        </div>
      )}
    </div>
  )
}

/* ---------------------------------------------------------------- translate */
function TranslateResult({ a }) {
  const toast = useToast()
  const navigate = useNavigate()
  const r = a.result
  const [onlyFlagged, setOnlyFlagged] = useState(false)
  const pairs = r.pairs.map((p, i) => ({ ...p, i })).filter((p) => !onlyFlagged || !p.checked)
  const toDraft = async () => {
    try { const d = await api(`/analyses/${a.id}/to-draft`, { method: 'POST', body: {} }); navigate(`/lawyer/drafts/${d.id}`) } catch (e) { toast(e.message, { error: true }) }
  }
  return (
    <div className="col gap-16">
      <div className="row between wrap">
        <span className="small muted">{r.summary.paragraphs} paragraphs{r.summary.flagged ? ` · ${r.summary.flagged} to check` : ''}</span>
        <div className="row wrap">
          {r.summary.flagged > 0 && <label className="check row gap-8 small"><input type="checkbox" checked={onlyFlagged} onChange={(e) => setOnlyFlagged(e.target.checked)} />Only paragraphs to check</label>}
          <button className="btn btn-primary" onClick={toDraft}><PenLine />Edit as a draft</button>
        </div>
      </div>
      <div className="card">
        {pairs.map((p) => (
          <div key={p.i} className={`pair ${p.checked ? '' : 'flag'}`}>
            <div className="muted">{p.source}</div>
            <div>{p.translation}{!p.checked && <div className="small mt-4">
              {(p.flags || ['Check for untranslated text']).map(flag => <p key={flag}>{flag}</p>)}
            </div>}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- chronology */
function ChronologyResult({ a }) {
  const r = a.result
  const [open, setOpen] = useState(null)
  if (!r.events.length) return <div className="card"><Empty icon={CalendarClock} title="No dated events found">Upload the case papers (plaint, notices, orders) and run again.</Empty></div>
  return (
    <div className="col gap-16">
      {r.by === 'rules' && <div className="notice">Events were listed from the dated sentences in the documents. Run again later for short event descriptions.</div>}
      <div className="card">
        {r.events.map((e, i) => (
          <div key={i} className={`event-row ${e.upcoming ? 'upcoming' : ''}`}>
            <div><b className="small">{fmtDate(`${e.date}T12:00:00+05:30`, { weekday: false, year: true })}</b>{e.upcoming && <div className="tiny muted">Upcoming</div>}</div>
            <div className="col gap-4">
              <div className="small">{e.event}</div>
              <div className="tiny muted row gap-4 wrap">
                <span>{e.source_name}{e.ref ? `, ${e.ref}` : ''}</span>
                {e.quote && <button className="btn btn-ghost btn-sm" style={{ height: 22, padding: '0 6px' }} onClick={() => setOpen(open === i ? null : i)}><Quote size={11} />{open === i ? 'Hide source' : 'Source'}</button>}
              </div>
              {open === i && <div className="cite-quote">{e.quote}</div>}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

/* ================================================================ playbooks */
const EMPTY_RULE = { topic: '', position: '', keywords: [], risk: 'medium', required: true, preferred: '' }

function Playbooks() {
  const { data, error, loading, reload } = useApi('/review/presets')
  const [edit, setEdit] = useState(null)
  const [confirm, setConfirm] = useState(null)
  if (loading) return <PageLoader />
  if (error) return <ErrorState error={error} onRetry={reload} />
  return (
    <div className="col gap-16" style={{ maxWidth: 980 }}>
      <div className="row between"><p className="small muted">A playbook is your firm's standard position on each clause. Reviews flag where a document departs from it.</p>
        <button className="btn btn-primary" onClick={() => setEdit({ name: '', description: '', doc_kind: 'agreement', rules: [{ ...EMPTY_RULE }] })}><Plus />New playbook</button></div>
      <div className="card list">
        {data.playbooks.map((p) => (
          <div key={p.key || p.id} className="list-item">
            <span className="doc-icon"><ListChecks size={15} /></span>
            <div className="grow"><b className="small">{p.name}</b><div className="tiny muted">{p.builtin ? 'Built in' : 'Yours'} · {p.rules.length} points{p.description ? ` · ${p.description}` : ''}</div></div>
            {p.builtin
              ? <button className="btn btn-sm" onClick={() => setEdit({ name: `${p.name} (my version)`, description: p.description, doc_kind: p.doc_kind, rules: p.rules.map((r) => ({ ...r })) })}>Copy & edit</button>
              : <><button className="btn btn-ghost btn-sm" onClick={() => setEdit(p)}><SquarePen />Edit</button><button className="btn btn-ghost btn-icon btn-sm" aria-label="Delete playbook" onClick={() => setConfirm(p)}><Trash2 /></button></>}
          </div>
        ))}
      </div>
      {edit && <PlaybookEditor pb={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload() }} />}
      {confirm && <Confirm danger title="Delete playbook?" confirmLabel="Delete" message={`“${confirm.name}” will be removed. Past reviews keep their results.`} onClose={() => setConfirm(null)}
        onConfirm={async () => { await api(`/review/playbooks/${confirm.id}`, { method: 'DELETE' }); setConfirm(null); reload() }} />}
    </div>
  )
}

function PlaybookEditor({ pb, onClose, onSaved }) {
  const toast = useToast()
  const [f, setF] = useState({ name: pb.name, description: pb.description || '', doc_kind: pb.doc_kind || 'agreement', rules: pb.rules.map((r) => ({ ...EMPTY_RULE, ...r, keywordsText: (r.keywords || []).join(', ') })) })
  const [busy, setBusy] = useState(false)
  const setRule = (i, patch) => setF({ ...f, rules: f.rules.map((r, j) => (j === i ? { ...r, ...patch } : r)) })
  const valid = f.name.trim().length >= 2 && f.rules.length > 0 && f.rules.every((r) => r.topic.trim().length >= 2 && r.position.trim().length >= 5)
  const save = async () => {
    setBusy(true)
    const body = { ...f, rules: f.rules.map(({ keywordsText, ...r }) => ({ ...r, id: r.id || undefined, keywords: (keywordsText || '').split(',').map((k) => k.trim()).filter(Boolean) })) }
    try {
      await api(pb.id ? `/review/playbooks/${pb.id}` : '/review/playbooks', { method: pb.id ? 'PUT' : 'POST', body })
      toast('Playbook saved'); onSaved()
    } catch (e) { toast(e.message, { error: true }); setBusy(false) }
  }
  return (
    <Modal wide title={pb.id ? 'Edit playbook' : 'New playbook'} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={!valid || busy} onClick={save}>{busy && <span className="spinner" />}Save</button></>}>
      <div className="grid-2">
        <Field label="Name"><input className="input" maxLength={160} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Used for"><input className="input" maxLength={48} value={f.doc_kind} onChange={(e) => setF({ ...f, doc_kind: e.target.value })} placeholder="agreement, lease, NDA…" /></Field>
      </div>
      <Field label="Description"><input className="input" maxLength={1000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      {f.rules.map((r, i) => (
        <div key={i} className="card card-pad col gap-8" style={{ background: 'var(--bg-soft)' }}>
          <div className="row gap-8">
            <input className="input grow" maxLength={120} placeholder="Clause / topic, e.g. Limitation of liability" value={r.topic} onChange={(e) => setRule(i, { topic: e.target.value })} />
            <select className="select" style={{ width: 130 }} value={r.risk} onChange={(e) => setRule(i, { risk: e.target.value })}><option value="high">High risk</option><option value="medium">Medium risk</option><option value="low">Low risk</option></select>
            <button className="btn btn-ghost btn-icon btn-sm" disabled={f.rules.length === 1} onClick={() => setF({ ...f, rules: f.rules.filter((_, j) => j !== i) })} aria-label="Remove point"><Trash2 /></button>
          </div>
          <textarea className="textarea" rows={2} maxLength={1500} placeholder="Your standard position" value={r.position} onChange={(e) => setRule(i, { position: e.target.value })} />
          <textarea className="textarea" rows={2} maxLength={3000} placeholder="Preferred clause wording (optional - offered as the fix)" value={r.preferred} onChange={(e) => setRule(i, { preferred: e.target.value })} />
          <div className="row gap-12 wrap">
            <input className="input grow" placeholder="Keywords to find the clause, comma separated (optional)" value={r.keywordsText || ''} onChange={(e) => setRule(i, { keywordsText: e.target.value })} />
            <label className="check row gap-8 small nowrap"><input type="checkbox" checked={r.required} onChange={(e) => setRule(i, { required: e.target.checked })} />Must be present</label>
          </div>
        </div>
      ))}
      <div><button className="btn btn-sm" disabled={f.rules.length >= 25} onClick={() => setF({ ...f, rules: [...f.rules, { ...EMPTY_RULE }] })}><Plus />Add point</button></div>
    </Modal>
  )
}

