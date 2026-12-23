/* Drafting: templates or plain instructions -> a first draft filled from the matter -> edit, refine clauses,
   version, share for the client's approval, finalise and export to Word. */
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft, Check, CircleCheck, Download, FileText, GitCompareArrows, History, Languages, PenLine, Plus, RotateCcw,
  Save, Send, ShieldCheck, Sparkles, SquarePen, Trash2, Upload, WandSparkles, X,
} from 'lucide-react'
import { Confirm, Empty, ErrorState, Field, Markdown, Modal, PageLoader, Tabs, useToast } from '../../components/ui'
import { MatterPicker, Redline, StatusPill, useMatters, withBlanks } from '../../components/Workspace'
import { Receipt, SignatureList, SignModal } from '../../components/Signatures'
import { api, downloadFile } from '../../lib/api'
import { fmtDateTime, timeAgo } from '../../lib/format'
import { useApi, useDebounced } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const STATUS_FILTERS = [
  { value: '', label: 'All' }, { value: 'draft', label: 'Drafts' }, { value: 'client_review', label: 'With client' },
  { value: 'changes_requested', label: 'Changes requested' }, { value: 'approved', label: 'Approved' }, { value: 'final', label: 'Final' },
]

/* ================================================================ list */
export function DraftsPage() {
  const [tab, setTab] = useState('drafts')
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Drafting</h1><p>Notices, agreements, petitions and affidavits - drafted from your matter facts, ready to edit and share.</p></div>
        <Link className="btn btn-primary" to="/lawyer/drafts/new"><Plus />New draft</Link>
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'drafts', label: 'Drafts' }, { value: 'templates', label: 'Templates' }, { value: 'signed', label: 'Signed copies' }]} />
      <div className="mt-24">{tab === 'drafts' ? <DraftList /> : tab === 'signed' ? <SignatureList /> : <TemplatesManager />}</div>
    </div>
  )
}

function DraftList() {
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const dq = useDebounced(q, 300)
  const { data, error, loading, reload } = useApi('/drafts', { query: { status: status || undefined, q: dq || undefined } })
  useEvent('draft.updated', () => reload())
  return (
    <div className="col gap-16">
      <div className="row wrap between">
        <div className="chips">{STATUS_FILTERS.map((s) => <button key={s.value} className={`chip ${status === s.value ? 'on' : ''}`} onClick={() => setStatus(s.value)}>{s.label}</button>)}</div>
        <input className="input" style={{ maxWidth: 260 }} placeholder="Search drafts" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {loading ? <PageLoader /> : error ? <ErrorState error={error} onRetry={reload} /> : data.length === 0 ? (
        <div className="card"><Empty icon={PenLine} title="No drafts yet" action={<Link className="btn btn-primary" to="/lawyer/drafts/new"><Plus />New draft</Link>}>
          Pick a template or describe what you need. Names, dates and amounts are taken from the case so you only fill what's missing.
        </Empty></div>
      ) : (
        <div className="card list">
          {data.map((d) => (
            <Link key={d.id} to={`/lawyer/drafts/${d.id}`} className="list-item clickable">
              <span className="doc-icon"><PenLine size={15} /></span>
              <div className="grow">
                <div className="row gap-4"><b className="ellipsis">{d.title}</b></div>
                <div className="small muted ellipsis">{d.kind_label}{d.case_title ? ` · ${d.case_title}` : d.client_name ? ` · ${d.client_name}` : ''} · v{d.version} · {timeAgo(d.updated_at)}</div>
              </div>
              {d.open_blanks > 0 && d.status !== 'generating' && <span className="badge">{d.open_blanks} to fill</span>}
              <StatusPill status={d.status} label={d.status_label} />
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}

/* ================================================================ new draft */
export function NewDraft() {
  const toast = useToast()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const matters = useMatters()
  const { data: catalog, error, loading, reload } = useApi('/drafting/templates')
  const [pick, setPick] = useState(() => (params.get('template') ? { template_key: params.get('template') }
    : params.get('template_id') ? { template_id: params.get('template_id') } : null))
  const [matter, setMatter] = useState({ case_id: params.get('case') || null, client_id: params.get('client') || null })
  const [instructions, setInstructions] = useState('')
  const [language, setLanguage] = useState('en')
  const [prep, setPrep] = useState(null)
  const [answers, setAnswers] = useState({})
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [filter, setFilter] = useState('all')

  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>

  const all = [...catalog.builtin, ...catalog.custom]
  const shown = filter === 'all' ? all : filter === 'freeform' ? [] : all.filter((t) => t.category === filter)
  const pickedTemplate = pick && all.find((t) => (pick.template_key ? t.key === pick.template_key : t.id === pick.template_id))
  const pickedLabel = pickedTemplate?.title || (pick?.kind ? catalog.freeform_kinds.find((k) => k.key === pick.kind)?.label : '')

  const prepare = async () => {
    setBusy(true)
    try {
      const r = await api('/drafts/prepare', { method: 'POST', body: { ...pick, ...matter, instructions } })
      setPrep(r)
      setTitle(r.title)
      setAnswers(Object.fromEntries(r.questions.map((q) => [q.key, q.value || ''])))
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  const create = async () => {
    setBusy(true)
    try {
      const d = await api('/drafts', { method: 'POST', body: { ...pick, ...matter, instructions, language, title, answers } })
      navigate(`/lawyer/drafts/${d.id}`, { replace: true })
    } catch (e) { toast(e.message, { error: true }); setBusy(false) }
  }

  return (
    <div className="page" style={{ maxWidth: 980 }}>
      <Link to="/lawyer/drafts" className="btn btn-ghost btn-sm mb-16"><ArrowLeft />Drafting</Link>
      <div className="page-head"><div><h1>New draft</h1><p>{prep ? 'Check the facts found and fill in anything missing.' : 'Choose what to draft and the matter it is for.'}</p></div></div>

      {!prep ? (
        <div className="col gap-16">
          <div className="card card-pad col gap-12">
            <div className="row between wrap"><h3>1. What are you drafting?</h3>
              <div className="chips">
                <button className={`chip ${filter === 'all' ? 'on' : ''}`} onClick={() => setFilter('all')}>All templates</button>
                {catalog.categories.filter((c) => all.some((t) => t.category === c.key)).map((c) => <button key={c.key} className={`chip ${filter === c.key ? 'on' : ''}`} onClick={() => setFilter(c.key)}>{c.label}</button>)}
                <button className={`chip ${filter === 'freeform' ? 'on' : ''}`} onClick={() => setFilter('freeform')}>From instructions</button>
              </div>
            </div>
            {filter !== 'freeform' && (
              <div className="tool-grid">
                {shown.map((t) => {
                  const on = pick && (t.key ? pick.template_key === t.key : pick.template_id === t.id)
                  return (
                    <button key={t.key || t.id} type="button" className={`tool ${on ? 'on' : ''}`} onClick={() => setPick(t.key ? { template_key: t.key } : { template_id: t.id })}>
                      <FileText /><b className="small">{t.title}</b><span className="tiny muted clamp-3">{t.description || t.category_label}</span>
                    </button>
                  )
                })}
              </div>
            )}
            {filter === 'freeform' && (
              <div className="tool-grid">
                {catalog.freeform_kinds.map((k) => (
                  <button key={k.key} type="button" className={`tool ${pick?.kind === k.key ? 'on' : ''}`} onClick={() => setPick({ kind: k.key })}>
                    <WandSparkles /><b className="small">{k.label}</b><span className="tiny muted">Drafted from your instructions</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="card card-pad col gap-12">
            <h3>2. Matter</h3>
            <MatterPicker value={matter} onChange={setMatter} matters={matters} />
          </div>
          <div className="card card-pad col gap-12">
            <h3>3. Instructions</h3>
            <Field label={pick?.kind ? 'What should the document say?' : 'Anything specific? (optional)'} hint="Key facts, the outcome you want, tone, deadlines. The draft uses only what you give here and the case record.">
              <textarea className="textarea" rows={5} maxLength={6000} value={instructions} onChange={(e) => setInstructions(e.target.value)}
                placeholder={pick?.kind ? 'e.g. Reply to the notice dated 3 March denying the claim; payment was made on 12 Feb by NEFT.' : 'e.g. Demand payment within 15 days; mention the two reminders sent in January.'} />
            </Field>
            <Field label="Language of the draft">
              <select className="select" style={{ maxWidth: 260 }} value={language} onChange={(e) => setLanguage(e.target.value)}>
                {catalog.languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
              </select>
            </Field>
          </div>
          <div className="row between">
            <span className="small muted">{pickedLabel ? `Drafting: ${pickedLabel}` : 'Choose a template or a document type.'}</span>
            <button className="btn btn-primary" disabled={!pick || busy || (pick.kind && instructions.trim().length < 10)} onClick={prepare}>{busy && <span className="spinner" />}Continue</button>
          </div>
        </div>
      ) : (
        <div className="col gap-16">
          <div className="card card-pad col gap-12">
            <Field label="Title"><input className="input" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
            <div className="row wrap gap-4">
              {prep.case_title && <span className="badge">{prep.case_title}</span>}
              {prep.client_name && <span className="badge">{prep.client_name}</span>}
              {prep.found > 0 && <span className="badge badge-soft"><CircleCheck />{prep.found} fact{prep.found > 1 ? 's' : ''} found in the record</span>}
            </div>
          </div>
          {prep.questions.length > 0 && (
            <div className="card card-pad col gap-12">
              <h3>Facts for the draft</h3>
              <p className="small muted">Leave anything you don't know yet - it will appear as a highlighted blank you can fill later.</p>
              <div className="grid-2">
                {prep.questions.map((q) => (
                  <div key={q.key} style={q.kind === 'longtext' ? { gridColumn: '1 / -1' } : undefined}>
                    <Field label={q.label} hint={q.found_in ? undefined : q.hint}>
                      {q.kind === 'longtext'
                        ? <textarea className="textarea" rows={3} value={answers[q.key] || ''} onChange={(e) => setAnswers({ ...answers, [q.key]: e.target.value })} placeholder={q.hint} />
                        : <input className="input" value={answers[q.key] || ''} onChange={(e) => setAnswers({ ...answers, [q.key]: e.target.value })} placeholder={q.hint} />}
                    </Field>
                    {q.found_in && <span className="q-found"><Check size={12} />From {q.found_in}</span>}
                  </div>
                ))}
              </div>
            </div>
          )}
          <div className="row between">
            <button className="btn" onClick={() => setPrep(null)}><ArrowLeft />Back</button>
            <button className="btn btn-primary" disabled={busy || !title.trim()} onClick={create}>{busy && <span className="spinner" />}<Sparkles />Draft it</button>
          </div>
        </div>
      )}
    </div>
  )
}

/* ================================================================ editor */
export function DraftEditor() {
  const { draftId } = useParams()
  const toast = useToast()
  const navigate = useNavigate()
  const { data: d, error, loading, reload, setData } = useApi(`/drafts/${draftId}`)
  const [editing, setEditing] = useState(false)
  const [body, setBody] = useState('')
  const [saving, setSaving] = useState(false)
  const [sel, setSel] = useState(null)        // { start, end, text }
  const [instruction, setInstruction] = useState('')
  const [refining, setRefining] = useState(false)
  const [proposal, setProposal] = useState(null)
  const [modal, setModal] = useState(null)    // share | finalize | delete | version
  const [viewVersion, setViewVersion] = useState(null)
  const editor = useRef(null)

  useEvent('draft.updated', (e) => { if (e.id === draftId) reload() })
  useEffect(() => { if (d && !editing) setBody(d.body) }, [d, editing])

  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>

  const dirty = editing && body !== d.body
  const ready = d.status !== 'generating' && d.status !== 'failed'

  const save = async (note) => {
    setSaving(true)
    try {
      const next = await api(`/drafts/${d.id}`, { method: 'PATCH', body: { body, note: note || undefined } })
      setData(next)
      return next
    } catch (e) { toast(e.message, { error: true }); return null } finally { setSaving(false) }
  }
  const act = async (fn, msg) => {
    try { const next = await fn(); if (next) setData(next); if (msg) toast(msg) } catch (e) { toast(e.message, { error: true }) }
  }

  const onSelect = () => {
    const el = editor.current
    if (!el) return
    const { selectionStart: start, selectionEnd: end } = el
    const text = body.slice(start, end)
    setSel(text.trim().length >= 2 ? { start, end, text } : null)
  }
  const refine = async () => {
    if (!sel || instruction.trim().length < 2) return
    setRefining(true)
    try {
      if (dirty && !(await save('Edited'))) return
      const r = await api(`/drafts/${d.id}/refine`, { method: 'POST', body: { passage: sel.text, instruction: instruction.trim() } })
      setProposal({ ...r, start: sel.start, end: sel.end })
    } catch (e) { toast(e.message, { error: true }) } finally { setRefining(false) }
  }
  const acceptProposal = async () => {
    const next = body.slice(0, proposal.start) + proposal.revised + body.slice(proposal.end)
    setBody(next)
    setProposal(null); setSel(null); setInstruction('')
    setSaving(true)
    try {
      setData(await api(`/drafts/${d.id}`, { method: 'PATCH', body: { body: next, note: `Revised: ${instruction.trim().slice(0, 120)}` } }))
      toast('Clause updated')
    } catch (e) { toast(e.message, { error: true }) } finally { setSaving(false) }
  }
  const jumpToBlank = (blank) => {
    if (!editing) setEditing(true)
    setTimeout(() => {
      const el = editor.current
      if (!el) return
      const i = el.value.indexOf(`[● ${blank}]`)
      if (i >= 0) { el.focus(); el.setSelectionRange(i, i + blank.length + 4) }
    }, 30)
  }
  const compareVersion = async (v) => {
    try {
      const a = await api('/analyses', { method: 'POST', body: { kind: 'compare', case_id: d.case_id || undefined, sources: [{ type: 'version', id: v.id }, { type: 'draft', id: d.id }] } })
      navigate(`/lawyer/review/${a.id}`)
    } catch (e) { toast(e.message, { error: true }) }
  }

  return (
    <div className="page wide" style={{ maxWidth: 1400 }}>
      <Link to="/lawyer/drafts" className="btn btn-ghost btn-sm mb-16"><ArrowLeft />Drafting</Link>
      <div className="page-head">
        <div>
          <div className="row gap-8 wrap"><h1 style={{ fontSize: 22 }}>{d.title}</h1><StatusPill status={d.status} label={d.status_label} /></div>
          <p>{d.kind_label} · v{d.version}{d.case_title ? ` · ${d.case_title}` : d.client_name ? ` · ${d.client_name}` : ''} · updated {timeAgo(d.updated_at)}</p>
        </div>
        {ready && (
          <div className="row wrap">
            {editing ? (
              <>
                <button className="btn" onClick={() => { setEditing(false); setBody(d.body); setSel(null) }}>Cancel</button>
                <button className="btn btn-primary" disabled={!dirty || saving} onClick={async () => { if (await save()) { setEditing(false); toast('Saved as a new version') } }}>{saving && <span className="spinner" />}<Save />Save</button>
              </>
            ) : (
              <>
                <button className="btn" onClick={() => setEditing(true)}><SquarePen />Edit</button>
                <button className="btn" onClick={() => downloadFile(`/drafts/${d.id}/export`, `${d.title}.docx`).catch((e) => toast(e.message, { error: true }))}><Download />Word</button>
                {d.case_id && <Link className="btn" to={`/lawyer/contracts?case=${d.case_id}&draft=${d.id}`}>Register contract</Link>}
                <Link className="btn" to={`/lawyer/review?tool=review&draft=${d.id}`}><ShieldCheck />Review</Link>
                {d.client_id && d.status !== 'final' && <button className="btn" onClick={() => setModal('share')}><Send />{d.status === 'client_review' ? 'Re-share' : 'Share with client'}</button>}
                {d.status !== 'final' && <button className="btn btn-primary" onClick={() => setModal('finalize')}><CircleCheck />Finalise</button>}
              </>
            )}
          </div>
        )}
      </div>

      {d.status === 'generating' && <div className="card card-pad row gap-12"><span className="spinner" /><div><b>Drafting…</b><div className="small muted">Filling in the facts and writing the narrative parts. This usually takes under a minute - you can leave this page.</div></div></div>}
      {d.status === 'failed' && (
        <div className="card card-pad col gap-12">
          <div className="notice strong">{d.error || "This draft couldn't be written."}</div>
          <div className="row"><button className="btn btn-primary" onClick={() => act(() => api(`/drafts/${d.id}/retry`, { method: 'POST' }))}><RotateCcw />Try again</button>
            <button className="btn btn-ghost" onClick={() => setModal('delete')}><Trash2 />Delete</button></div>
        </div>
      )}

      {ready && (
        <div className="ws-grid">
          <div className="col gap-12">
            {d.status === 'changes_requested' && d.client_comment && <div className="notice strong"><PenLine /><div><b>{d.client_name} asked for changes</b><div className="prewrap mt-4">{d.client_comment}</div></div></div>}
            <Receipt id={d.signature_id} />
            {d.status === 'approved' && <div className="notice"><CircleCheck /><div><b>Approved by {d.client_name}</b>{d.client_comment && <div className="prewrap mt-4">{d.client_comment}</div>}</div></div>}
            {editing ? (
              <>
                <textarea ref={editor} className="doc-editor" value={body} onChange={(e) => setBody(e.target.value)} onSelect={onSelect} onKeyUp={onSelect} onMouseUp={onSelect} spellCheck />
                {sel && (
                  <form className="sel-bar" onSubmit={(e) => { e.preventDefault(); refine() }}>
                    <WandSparkles size={18} />
                    <input className="input grow" autoFocus placeholder="How should this change? e.g. make it mutual, cap at 12 months' fees, simpler language" value={instruction} onChange={(e) => setInstruction(e.target.value)} />
                    <button className="btn btn-sm" style={{ background: 'var(--invert-fg)', color: 'var(--invert-bg)' }} disabled={refining || instruction.trim().length < 2}>{refining && <span className="spinner" />}Rewrite</button>
                    <button type="button" className="btn btn-ghost btn-icon btn-sm" style={{ color: 'inherit' }} onClick={() => setSel(null)} aria-label="Close"><X /></button>
                  </form>
                )}
                <p className="tiny muted">Tip: select a clause to have it rewritten. Blanks look like [● label]. Saving creates a new version.</p>
              </>
            ) : (
              <div className="doc-paper"><Markdown text={d.body} /></div>
            )}
          </div>
          <aside className="ws-side">
            <div className="card card-pad col gap-8">
              <div className="row between"><h3>To fill</h3><span className="badge">{d.blanks.length}</span></div>
              {d.blanks.length === 0 ? <p className="small muted">No blanks left.</p> : (
                <div className="col gap-4">{d.blanks.map((b, i) => <button key={i} className="btn btn-ghost btn-sm" style={{ justifyContent: 'flex-start' }} onClick={() => jumpToBlank(b)}><mark className="blank">{b}</mark></button>)}</div>
              )}
            </div>
            <div className="card card-pad col gap-8">
              <div className="row gap-8"><History size={16} /><h3>Versions</h3></div>
              <div className="col gap-4">
                {(d.versions || []).map((v) => (
                  <div key={v.id} className="row gap-8">
                    <span className="badge">v{v.version}</span>
                    <div className="grow"><div className="small ellipsis">{v.note || 'Saved'}</div><div className="tiny muted">{fmtDateTime(v.created_at)}</div></div>
                    {v.version !== d.version && (
                      <>
                        <button className="btn btn-ghost btn-icon btn-sm" title="View" aria-label={`View version ${v.version}`} onClick={async () => setViewVersion(await api(`/drafts/${d.id}/versions/${v.id}`))}><FileText /></button>
                        <button className="btn btn-ghost btn-icon btn-sm" title="Compare with current" aria-label={`Compare version ${v.version} with current`} onClick={() => compareVersion(v)}><GitCompareArrows /></button>
                      </>
                    )}
                  </div>
                ))}
              </div>
            </div>
            <div className="card card-pad col gap-8">
              <h3>More</h3>
              <Link className="btn btn-ghost btn-sm" style={{ justifyContent: 'flex-start' }} to={`/lawyer/review?tool=translate&draft=${d.id}`}><Languages />Translate</Link>
              {d.document_id ? <span className="small muted row gap-4"><Check size={13} />Saved to the matter's documents</span>
                : (d.case_id || d.client_id) && <button className="btn btn-ghost btn-sm" style={{ justifyContent: 'flex-start' }} onClick={() => act(() => api(`/drafts/${d.id}/save-document`, { method: 'POST' }), "Saved to the matter's documents")}><Upload />Save to documents</button>}
              <button className="btn btn-ghost btn-sm" style={{ justifyContent: 'flex-start' }} onClick={() => setModal('delete')}><Trash2 />Delete draft</button>
            </div>
          </aside>
        </div>
      )}

      {proposal && (
        <Modal wide title="Suggested rewrite" onClose={() => setProposal(null)} footer={<><button className="btn" onClick={() => setProposal(null)}>Discard</button><button className="btn btn-primary" onClick={acceptProposal}><Check />Use this</button></>}>
          <span className="badge">{proposal.nature === 'cosmetic' ? 'Wording only' : 'Changes meaning'}</span>
          <div className="doc-paper" style={{ minHeight: 0, padding: 20 }}><Redline segments={proposal.segments} /></div>
        </Modal>
      )}
      {viewVersion && (
        <Modal wide title={`Version ${viewVersion.version}`} onClose={() => setViewVersion(null)} footer={(
          <>
            <button className="btn" onClick={() => downloadFile(`/drafts/${d.id}/export`, `${d.title} v${viewVersion.version}.docx`, { version_id: viewVersion.id })}><Download />Word</button>
            <button className="btn btn-primary" onClick={async () => { await act(() => api(`/drafts/${d.id}/restore`, { method: 'POST', body: { version_id: viewVersion.id } }), `Version ${viewVersion.version} restored`); setViewVersion(null) }}><RotateCcw />Restore this version</button>
          </>
        )}>
          <p className="small muted">{viewVersion.note} · {fmtDateTime(viewVersion.created_at)}</p>
          <div className="doc-paper" style={{ minHeight: 0, padding: 24, maxHeight: '60vh', overflow: 'auto' }}><Markdown text={viewVersion.body} /></div>
        </Modal>
      )}
      {modal === 'share' && <ShareModal draft={d} onClose={() => setModal(null)} onDone={(next) => { setData(next); setModal(null); toast(`Shared with ${d.client_name}`) }} />}
      {modal === 'finalize' && <FinalizeModal draft={d} onClose={() => setModal(null)} onDone={(next) => { setData(next); setModal(null); toast('Marked final') }} />}
      {modal === 'delete' && <Confirm danger title="Delete this draft?" confirmLabel="Delete" message="Draft history will be removed. Signed copies and files saved to the matter are kept."
        onClose={() => setModal(null)} onConfirm={async () => { await api(`/drafts/${d.id}`, { method: 'DELETE' }); navigate('/lawyer/drafts') }} />}
    </div>
  )
}

function ShareModal({ draft, onClose, onDone }) {
  const toast = useToast()
  const [message, setMessage] = useState('')
  const [requestSignature, setRequestSignature] = useState(false)
  const [busy, setBusy] = useState(false)
  return (
    <Modal title={`Share with ${draft.client_name}`} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn btn-primary" disabled={busy} onClick={async () => { setBusy(true); try { onDone(await api(`/drafts/${draft.id}/share`, { method: 'POST', body: { message: message || undefined, version: draft.version, request_signature: requestSignature } })) } catch (e) { toast(e.message, { error: true }); setBusy(false) } }}>{busy && <span className="spinner" />}<Send />Share</button></>}>
      <p className="small muted">{draft.client_name} can read version {draft.version}, download it, and approve it or ask for changes.</p>
      {!draft.open_blanks && !draft.signature_id && <label className="check"><input type="checkbox" checked={requestSignature} onChange={e => setRequestSignature(e.target.checked)} />
        Request the client’s typed signature and password confirmation</label>}
      {draft.open_blanks > 0 && <div className="notice">There {draft.open_blanks === 1 ? 'is 1 blank' : `are ${draft.open_blanks} blanks`} still to fill in this draft.</div>}
      <Field label="Message (optional)"><textarea className="textarea" rows={3} maxLength={1000} value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Please check the dates and amounts in paragraph 3." /></Field>
    </Modal>
  )
}

function FinalizeModal({ draft, onClose, onDone }) {
  const toast = useToast()
  const [save, setSave] = useState(Boolean(draft.case_id || draft.client_id))
  const [busy, setBusy] = useState(false)
  return (
    <Modal title="Finalise this draft?" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn btn-primary" disabled={busy} onClick={async () => { setBusy(true); try { onDone(await api(`/drafts/${draft.id}/finalize`, { method: 'POST', body: { save_to_documents: save } })) } catch (e) { toast(e.message, { error: true }); setBusy(false) } }}>{busy && <span className="spinner" />}Finalise</button></>}>
      {draft.open_blanks > 0 && <div className="notice strong">{draft.open_blanks} blank{draft.open_blanks > 1 ? 's are' : ' is'} still unfilled.</div>}
      {draft.status === 'client_review' && <div className="notice">The client hasn't responded yet.</div>}
      {(draft.case_id || draft.client_id) && (
        <label className="check row gap-8"><input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} />Save a Word copy to the matter's documents (private to you)</label>
      )}
      <p className="small muted">You can still edit it later; editing moves it back to draft.</p>
    </Modal>
  )
}

/* ================================================================ templates */
const TEMPLATE_HELP = 'Write the document as you normally would. Use {{field_name}} for facts (e.g. {{client_name}}, {{notice_date}}) and {{ai.part_name}} where the assistant should write a passage from the facts (e.g. {{ai.facts}}).'

function TemplatesManager() {
  const toast = useToast()
  const { data, error, loading, reload } = useApi('/drafting/templates')
  const [edit, setEdit] = useState(null)   // template being edited / created
  const [view, setView] = useState(null)
  const [fromDoc, setFromDoc] = useState(false)
  const [confirm, setConfirm] = useState(null)
  if (loading) return <PageLoader />
  if (error) return <ErrorState error={error} onRetry={reload} />
  const openCustom = async (t) => setEdit(await api(`/drafting/custom-templates/${t.id}`))
  const openBuiltin = async (t) => setView(await api(`/drafting/templates/${t.key}`))
  return (
    <div className="col gap-16">
      <div className="card">
        <div className="card-head"><h3>Your templates</h3>
          <div className="row"><button className="btn btn-sm" onClick={() => setFromDoc(true)}><Upload />From a document</button>
            <button className="btn btn-sm btn-primary" onClick={() => setEdit({ title: '', category: 'custom', description: '', body: '' })}><Plus />New template</button></div>
        </div>
        {data.custom.length === 0 ? <Empty icon={FileText} title="No templates of your own yet">Turn your best precedents into templates - facts are filled from each matter automatically.</Empty> : (
          <div className="list">
            {data.custom.map((t) => (
              <div key={t.id} className="list-item">
                <span className="doc-icon"><FileText size={15} /></span>
                <div className="grow"><b className="small">{t.title}</b><div className="tiny muted">{t.category_label} · {t.field_count} field{t.field_count === 1 ? '' : 's'}</div></div>
                <Link className="btn btn-sm" to={`/lawyer/drafts/new?template_id=${t.id}`}>Use</Link>
                <button className="btn btn-ghost btn-sm" onClick={() => openCustom(t)}><SquarePen />Edit</button>
                <button className="btn btn-ghost btn-icon btn-sm" onClick={() => setConfirm(t)} aria-label="Delete template"><Trash2 /></button>
              </div>
            ))}
          </div>
        )}
      </div>
      <div className="card">
        <div className="card-head"><h3>Built-in templates</h3><span className="small muted">Indian formats, kept up to date with the new criminal laws</span></div>
        <div className="list">
          {data.builtin.map((t) => (
            <div key={t.key} className="list-item clickable" onClick={() => openBuiltin(t)}>
              <span className="doc-icon"><FileText size={15} /></span>
              <div className="grow"><b className="small">{t.title}</b><div className="tiny muted clamp-2">{t.category_label} · {t.description}</div></div>
              <Link className="btn btn-sm" to={`/lawyer/drafts/new?template=${t.key}`} onClick={(e) => e.stopPropagation()}>Use</Link>
            </div>
          ))}
        </div>
      </div>
      {view && (
        <Modal wide title={view.title} onClose={() => setView(null)} footer={<><button className="btn" onClick={() => { setEdit({ title: `${view.title} (my version)`, category: view.category, description: view.description, body: view.body }); setView(null) }}><Plus />Make my own copy</button><Link className="btn btn-primary" to={`/lawyer/drafts/new?template=${view.key}`}>Use template</Link></>}>
          <p className="small muted">{view.description}</p>
          <div className="row wrap gap-4">{view.fields.map((f) => <span key={f.key} className="badge">{f.label}</span>)}</div>
          <pre className="mono prewrap" style={{ maxHeight: '50vh', overflow: 'auto', background: 'var(--bg-soft)', padding: 14, borderRadius: 10 }}>{view.body}</pre>
        </Modal>
      )}
      {edit && <TemplateEditor tpl={edit} categories={data.categories} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload(); toast('Template saved') }} />}
      {fromDoc && <TemplateFromDocument categories={data.categories} onClose={() => setFromDoc(false)} onCreated={(t) => { setFromDoc(false); reload(); setEdit(t) }} />}
      {confirm && <Confirm danger title="Delete template?" confirmLabel="Delete" message={`“${confirm.title}” will be removed. Drafts already made from it are kept.`} onClose={() => setConfirm(null)}
        onConfirm={async () => { await api(`/drafting/custom-templates/${confirm.id}`, { method: 'DELETE' }); setConfirm(null); reload() }} />}
    </div>
  )
}

function TemplateEditor({ tpl, categories, onClose, onSaved }) {
  const toast = useToast()
  const [f, setF] = useState({ title: tpl.title, category: tpl.category, description: tpl.description || '', body: tpl.body || '' })
  const [busy, setBusy] = useState(false)
  const slots = useMemo(() => [...new Set([...(f.body.matchAll(/\{\{\s*([\w.]+)\s*\}\}/g))].map((m) => m[1]))], [f.body])
  const save = async () => {
    setBusy(true)
    try {
      await api(tpl.id ? `/drafting/custom-templates/${tpl.id}` : '/drafting/custom-templates', { method: tpl.id ? 'PUT' : 'POST', body: f })
      onSaved()
    } catch (e) { toast(e.message, { error: true }); setBusy(false) }
  }
  return (
    <Modal wide title={tpl.id ? 'Edit template' : 'New template'} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || f.title.trim().length < 2 || f.body.trim().length < 20} onClick={save}>{busy && <span className="spinner" />}Save</button></>}>
      <div className="grid-2">
        <Field label="Title"><input className="input" maxLength={200} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Type"><select className="select" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></Field>
      </div>
      <Field label="Description"><input className="input" maxLength={1000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
      <Field label="Template" hint={TEMPLATE_HELP}><textarea className="textarea mono" rows={14} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></Field>
      {slots.length > 0 && <div className="row wrap gap-4">{slots.map((s) => <span key={s} className={`badge ${s.startsWith('ai.') ? 'badge-soft' : ''}`}>{s.startsWith('ai.') ? <><Sparkles />{s.slice(3).replace(/_/g, ' ')}</> : s.replace(/_/g, ' ')}</span>)}</div>}
    </Modal>
  )
}

function TemplateFromDocument({ categories, onClose, onCreated }) {
  const toast = useToast()
  const { data: docs } = useApi('/documents')
  const [docId, setDocId] = useState('')
  const [category, setCategory] = useState('custom')
  const [busy, setBusy] = useState(false)
  const ready = (docs || []).filter((d) => d.status === 'ready')
  return (
    <Modal title="Template from a document" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn btn-primary" disabled={!docId || busy} onClick={async () => { setBusy(true); try { onCreated(await api('/drafting/custom-templates/from-document', { method: 'POST', body: { document_id: docId, category } })) } catch (e) { toast(e.message, { error: true }); setBusy(false) } }}>{busy && <span className="spinner" />}Create</button></>}>
      <p className="small muted">The document's text becomes the template. Then replace names, dates and amounts with {'{{fields}}'} so they're filled for each matter.</p>
      <Field label="Document"><select className="select" value={docId} onChange={(e) => setDocId(e.target.value)}><option value="">Choose…</option>{ready.map((d) => <option key={d.id} value={d.id}>{d.name}{d.case_title ? ` - ${d.case_title}` : ''}</option>)}</select></Field>
      <Field label="Type"><select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>{categories.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></Field>
    </Modal>
  )
}

/* ================================================================ client side */
export function ClientDrafts() {
  const [signed, setSigned] = useState(false)
  const { data, error, loading, reload } = useApi('/drafts')
  useEvent('draft.updated', () => reload())
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  return (
    <div className="page">
      <div className="page-head"><div><h1>Drafts for review</h1><p>Documents your lawyer has prepared for you to read and approve.</p></div></div>
      <Tabs value={signed ? 'signed' : 'drafts'} tabs={[{ value: 'drafts', label: 'Drafts' }, { value: 'signed', label: 'Signed copies' }]} onChange={v => setSigned(v === 'signed')} />
      {signed ? <SignatureList /> : data.length === 0 ? <div className="card"><Empty icon={PenLine} title="Nothing to review">When your lawyer shares a draft with you, it appears here.</Empty></div> : (
        <div className="card list">
          {data.map((d) => (
            <Link key={d.id} to={`/client/drafts/${d.id}`} className="list-item clickable">
              <span className="doc-icon"><PenLine size={15} /></span>
              <div className="grow"><b className="ellipsis">{d.title}</b><div className="small muted">{d.kind_label}{d.case_title ? ` · ${d.case_title}` : ''} · shared {timeAgo(d.shared_at)}</div></div>
              <span className={`badge ${d.status === 'client_review' ? 'badge-solid' : ''}`}>{d.status === 'client_review' ? 'Waiting for you' : d.status_label}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}

export function ClientDraftView() {
  const [signing, setSigning] = useState(null)
  const { draftId } = useParams()
  const toast = useToast()
  const { data: d, error, loading, reload, setData } = useApi(`/drafts/${draftId}`)
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(null)
  useEvent('draft.updated', (e) => { if (e.id === draftId) reload() })
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const respond = async (decision) => {
    if (decision === 'changes' && comment.trim().length < 3) { toast('Tell your lawyer what should change.', { error: true }); return }
    setBusy(decision)
    try { setData(await api(`/drafts/${d.id}/respond`, { method: 'POST', body: { decision, version: d.version, comment: comment.trim() || undefined } })); setComment(''); toast(decision === 'approve' ? 'Approved - your lawyer has been told' : 'Sent to your lawyer') } catch (e) { toast(e.message, { error: true }) } finally { setBusy(null) }
  }
  return (
    <div className="page" style={{ maxWidth: 980 }}>
      <Link to="/client/drafts" className="btn btn-ghost btn-sm mb-16"><ArrowLeft />Drafts</Link>
      <div className="page-head">
        <div><h1 style={{ fontSize: 22 }}>{d.title}</h1><p>{d.kind_label} · version {d.version}{d.author ? ` · from ${d.author}` : ''}</p></div>
        <button className="btn" onClick={() => downloadFile(`/drafts/${d.id}/export`, `${d.title}.docx`).catch((e) => toast(e.message, { error: true }))}><Download />Download</button>
      </div>
      <Receipt id={d.signature_id} />
      {signing === d.id + ':' + d.version && d.status === 'client_review' && <SignModal draft={d} onClose={() => setSigning(null)}
        onSigned={next => { setData(next); setSigning(null); toast('Signed copy saved') }} />}
      {d.status === 'client_review' ? (
        <div className="card card-pad col gap-12 mb-16">
          <b>Please read this draft and let your lawyer know.</b>
          <textarea className="textarea" rows={3} maxLength={4000} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Anything to correct or add? (needed if you ask for changes)" />
          <div className="row"><button className="btn" disabled={!!busy} onClick={() => respond('changes')}>{busy === 'changes' && <span className="spinner" />}Ask for changes</button>
            {d.signature_requested ? <button className="btn btn-primary" disabled={!!busy} onClick={() => setSigning(d.id + ':' + d.version)}>Sign version</button>
              : <button className="btn btn-primary" disabled={!!busy} onClick={() => respond('approve')}>{busy === 'approve' && <span className="spinner" />}<Check />Approve</button>}</div>
        </div>
      ) : (
        <div className="notice mb-16"><CircleCheck /><div>{d.status === 'approved' ? 'You approved this draft.' : d.status === 'changes_requested' ? 'You asked for changes. Your lawyer will share an updated version.' : d.status === 'final' ? 'This document is final.' : 'Your lawyer is working on this draft.'}{d.client_comment && <div className="prewrap mt-4 muted">“{d.client_comment}”</div>}</div></div>
      )}
      <div className="doc-paper"><Markdown text={d.body} /></div>
      {d.blanks?.length > 0 && <p className="small muted mt-12">Highlighted blanks like {withBlanks('[● date]')} are details still to be filled in.</p>}
    </div>
  )
}
