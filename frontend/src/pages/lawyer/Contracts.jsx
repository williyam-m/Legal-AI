import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, BadgeCheck, ChevronRight, Download, FileSignature, Plus, RefreshCw, Search } from 'lucide-react'
import { CaseSelect, FileLink, FileSelect } from '../../components/PracticeTools'
import { Empty, ErrorState, Field, Modal, PageLoader, useToast } from '../../components/ui'
import { api, downloadFile } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { dayKey, fmtDate, fmtDateTime } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'
import { RunHistory } from './Workflows'

const stages = { intake: 'Intake', review: 'Review', approval: 'Approval', signature: 'Signature', executed: 'Executed', archived: 'Archived' }
const actions = { intake: 'Registered contract', review: 'Started review', submit: 'Requested approval', approve: 'Approved', return: 'Returned to review', file: 'Filed execution record', archive: 'Archived' }
const due = c => c.stage === 'executed' && c.notice_on && c.notice_on <= dayKey(new Date())
const waiting = (c, id) => c.stage === 'approval' && c.reviewers.includes(id) && !c.approved.includes(id)
const shortDate = date => fmtDate(date, { weekday: false, year: true })

export default function Contracts() {
  const { contractId } = useParams()
  if (contractId) return <ContractDetail key={contractId} id={contractId} />
  return <Register />
}

function Register() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const caseId = params.get('case') || ''
  const [adding, setAdding] = useState(!!params.get('draft'))
  const [q, setQ] = useState('')
  const [view, setView] = useState('all')
  const list = useApi('/contracts', { query: { case_id: caseId } })
  useEvent('case.updated', e => { if (e.kind === 'contract') list.reload() })
  const rows = (list.data || []).filter(c => [c.title, c.case_title, c.counterparty, c.value, c.source_name].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
  const filters = [
    ['all', 'Active', c => !['archived', 'executed'].includes(c.stage)],
    ['mine', 'Awaiting me', c => waiting(c, user.id)],
    ['executed', 'Executed', c => c.stage === 'executed'],
    ['due', 'Renewal due', due],
    ['archived', 'Archived', c => c.stage === 'archived'],
  ]
  const visible = rows.filter(filters.find(f => f[0] === view)[2])
  return <div className="page practice-page">
    <div className="page-head">
      <div><h1>Contracts</h1><p>Review agreements, collect decisions and keep signed records with the case.</p></div>
      <button className="btn btn-primary" onClick={() => setAdding(true)}><Plus />New contract</button>
    </div>
    <div className="practice-search mb-16">
      <Field label="Search contracts"><div className="input-icon"><Search /><input className="input" value={q} onChange={e => setQ(e.target.value)} placeholder="Agreement, party or file" /></div></Field>
      <CaseSelect optional caseId={caseId} onChange={id => setParams(id ? { case: id } : {})} />
    </div>
    <div className="chips mb-16">{filters.map(([key, name, test]) =>
      <button key={key} aria-pressed={view === key} className={`chip ${view === key ? 'on' : ''}`} onClick={() => setView(key)}>{name} · {rows.filter(test).length}</button>)}</div>
    {list.loading ? <PageLoader /> : list.error ? <ErrorState error={list.error} onRetry={list.reload} /> :
      !visible.length ? <div className="card"><Empty icon={FileSignature} title="No contracts in this view">Start with a case draft or a document already on file.</Empty></div> :
        <div className="card list">{visible.map(c => <Link key={c.id} to={`/lawyer/contracts/${c.id}`} className="list-item clickable">
          <span className="doc-icon"><FileSignature size={16} /></span>
          <div className="grow"><b>{c.title}</b><div className="small muted">{c.counterparty} · {c.case_title}</div>
            {c.notice_on && <div className="tiny">{due(c) ? 'Renewal review due' : 'Notice date'} · {shortDate(c.notice_on)}</div>}
          </div>
          <div className="col gap-4"><span className="badge">{stages[c.stage]}</span>
            {c.stage === 'approval' && <span className="tiny muted">{c.approved.length}/{c.reviewers.length} approved</span>}</div>
          <ChevronRight size={15} />
        </Link>)}</div>}
    {adding && <TermsEditor caseId={caseId} draftId={params.get('draft')} onClose={() => { setAdding(false); setParams(caseId ? { case: caseId } : {}) }}
      onSaved={c => navigate('/lawyer/contracts/' + c.id, { replace: !!params.get('draft') })} />}
  </div>
}

function TermsEditor({ contract: c, caseId, draftId, onClose, onSaved }) {
  const toast = useToast()
  const [id, setId] = useState(caseId)
  const [source, setSource] = useState(c ? c.source_type + '/' + c.source_id : draftId ? 'draft/' + draftId : '')
  const [terms, setTerms] = useState({ title: c?.title || '', counterparty: c?.counterparty || '', value: c?.value || '', renewal: c?.renewal || '', notice_days: c?.notice_days ?? 30 })
  const [busy, setBusy] = useState(false)
  const docs = useApi('/documents', { query: { case_id: id }, enabled: !!id })
  const drafts = useApi('/drafts', { query: { case_id: id }, enabled: !!id })
  const options = [
    ...(drafts.data || []).filter(d => d.version && !['generating', 'failed'].includes(d.status)).map(d => ({ ...d, key: 'draft/' + d.id, label: d.title + ' · v' + d.version })),
    ...(docs.data || []).filter(d => d.status === 'ready').map(d => ({ ...d, key: 'document/' + d.id, label: d.name })),
  ].filter(d => d.case_id === id)
  const selected = options.find(d => d.key === source)
  const field = (key, label, max, type = 'text') => <Field label={label}>
    <input className="input" type={type} maxLength={max} min={type === 'number' ? 0 : undefined} max={type === 'number' ? 730 : undefined}
      value={terms[key]} onChange={e => setTerms({ ...terms, [key]: e.target.value })} />
  </Field>
  const save = async () => {
    setBusy(true)
    const data = { ...terms, renewal: terms.renewal || null, notice_days: Number(terms.notice_days),
      source_type: source.split('/')[0], source_id: selected.id, version: selected.version || null }
    try {
      const result = await api(c ? `/contracts/${c.id}/decisions` : `/contracts/case/${id}`,
        { method: 'POST', body: c ? { revision: c.revision, action: 'review', terms: data } : data })
      onSaved(result)
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return <Modal wide title={c ? 'Confirm review version' : 'New contract'} onClose={busy ? undefined : onClose}
    footer={<button className="btn btn-primary" onClick={save} disabled={!selected || terms.title.trim().length < 2 || terms.counterparty.trim().length < 2 || terms.notice_days === '' || busy}>
      {c ? 'Start review' : 'Register contract'}</button>}>
    {!c && <CaseSelect caseId={id} onChange={next => { setId(next); setSource('') }} />}
    {id && <div className="col gap-8">
      <Field label="Agreement on file"><select className="select" value={source} onChange={e => setSource(e.target.value)}>
        <option value="">Select a document or draft</option>
        {options.map(d => <option key={d.key} value={d.key}>{d.label}</option>)}
      </select></Field>
      {(docs.error || drafts.error) && <ErrorState error={docs.error || drafts.error} onRetry={() => { docs.reload(); drafts.reload() }} />}
      <div className="row small wrap"><Link className="link" to={`/lawyer/cases/${id}?tab=documents`}>Case documents</Link>
        <Link className="link" to={`/lawyer/drafts/new?case=${id}`}>Create draft</Link></div>
    </div>}
    <div className="grid-2">{field('title', 'Contract title', 180)}{field('counterparty', 'Counterparty', 200)}
      {field('value', 'Contract value (optional)', 80)}{field('renewal', 'Renewal date (optional)', undefined, 'date')}</div>
    {terms.renewal && field('notice_days', 'Days before renewal to notify the case lead', undefined, 'number')}
    <p className="notice small">{c ? 'Starting review clears pending approvals. Previous decisions stay in the history.' : 'Only your practice sees this record. Renewal alerts start once execution is recorded.'}</p>
  </Modal>
}

function ContractDetail({ id }) {
  const { user } = useAuth()
  const { data: c, error, loading, reload, setData } = useApi('/contracts/' + id)
  const team = useApi('/team')
  const toast = useToast()
  const [dialog, setDialog] = useState(null)
  const [busy, setBusy] = useState(false)
  const [reviewers, setReviewers] = useState([])
  const [note, setNote] = useState('')
  const [copy, setCopy] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const draft = useApi(c?.source_type === 'draft' ? '/drafts/' + c.source_id : null)
  useEvent('draft.updated', e => { if (e.id === c?.source_id) draft.reload() })
  if (loading) return <PageLoader />
  if (error) return <ErrorState error={error} onRetry={reload} />
  const member = uid => team.data?.find(t => t.id === uid)?.name || 'Practice member'
  const active = !['executed', 'archived'].includes(c.stage)
  const changed = c.source_type === 'draft' && (draft.error || draft.data && (draft.data.version !== c.version || draft.data.case_id !== c.case_id))
  const show = action => { setNote(''); setReviewers([]); setConfirmed(false); setCopy(''); setDialog(action) }
  const saved = result => { setData(result); setDialog(null); draft.reload(); toast('Contract updated') }
  const submit = async () => {
    setBusy(true)
    try {
      saved(await api(`/contracts/${id}/decisions`, { method: 'POST', body: {
        action: dialog, revision: c.revision, note, reviewers, confirmed, executed_copy: copy || null,
      } }))
    } catch (e) { toast(e.message, { error: true }); if (e.status === 409) { setDialog(null); reload(); draft.reload() } } finally { setBusy(false) }
  }
  const decision = (key, label, primary = false) => <button className={`btn ${primary ? 'btn-primary' : ''}`} onClick={() => show(key)}>{label}</button>
  return <div className="page practice-page">
    <div className="row between wrap mb-16"><Link to="/lawyer/contracts" className="btn btn-sm btn-ghost"><ArrowLeft />Contracts</Link>
      <button className="btn btn-sm" onClick={() => { reload(); draft.reload() }}><RefreshCw />Refresh</button></div>
    <div className="page-head"><div><h1>{c.title}</h1><p>{c.counterparty} · <Link className="link" to={'/lawyer/cases/' + c.case_id}>{c.case_title}</Link></p></div>
      <span className="badge badge-solid">{stages[c.stage]}</span></div>
    {c.stage !== 'archived' && <ol className="contract-steps mb-16">{Object.entries(stages).slice(0, 5).map(([key, name], i) =>
      <li key={key} aria-current={key === c.stage ? 'step' : undefined}><span>0{i+1}</span>{name}</li>)}</ol>}
    <div className="practice-columns">
      <div className="col gap-16">
        <section className="card card-pad col gap-12">
          <h3>Agreement</h3>
          <div>{c.source_type === 'draft' ? <Link className="link" to={'/lawyer/drafts/' + c.source_id}>{c.source_name} · v{c.version}</Link>
            : <FileLink id={c.source_id} caseId={c.case_id}>{c.source_name}</FileLink>}</div>
          {active && changed && <p className="notice">This version has changed or is unavailable. Review the current source before continuing.</p>}
          {c.value && <p className="small">Value · {c.value}</p>}
          {c.renewal && <p className="small">Renews {shortDate(c.renewal)} · {due(c) ? 'Review due' : 'Notice'} {shortDate(c.notice_on)}</p>}
          {c.evidence?.id && <FileLink id={c.evidence.id} caseId={c.case_id}>Executed copy · {c.evidence.name}</FileLink>}
          {c.evidence?.receipt && <button className="btn" onClick={() => downloadFile(`/signatures/${c.evidence.receipt}/export`).catch(e => toast(e.message, { error: true }))}><Download />Signed version</button>}
          {active && !changed && <div className="row wrap">
            <Link className="btn btn-sm" to={`/lawyer/review?tool=review&case=${c.case_id}&${c.source_type}=${c.source_id}`}>Playbook review</Link>
            <Link className="btn btn-sm" to={`/lawyer/review?tool=compare&case=${c.case_id}&${c.source_type}=${c.source_id}`}>Compare versions</Link>
          </div>}
          {!!c.reviewers?.length && <div className="col gap-8">
            <h3>Approvers</h3>
            {c.reviewers.map(uid => <div key={uid} className="row between wrap small"><span>{member(uid)}</span>
              {c.approved.includes(uid) ? <span className="row gap-4"><BadgeCheck size={15} />Approved</span> : 'Pending'}</div>)}
          </div>}
          {c.stage === 'signature' && <p className="small muted">Obtain signatures outside the app or request the client’s signature from the draft. File only after checking all required signatures.</p>}
          {active && <div className="row wrap">
            {decision('review', c.stage === 'intake' ? 'Begin review' : 'Revise terms or source', c.stage === 'intake')}
            {!changed && c.stage === 'review' && decision('submit', 'Request approval', true)}
            {!changed && waiting(c, user.id) && decision('approve', 'Approve version', true)}
            {!changed && c.stage === 'signature' && decision('file', 'Record execution', true)}
            {['approval', 'signature'].includes(c.stage) && decision('return', 'Request changes')}
          </div>}
        </section>
        <section className="card card-pad col gap-12">
          <div className="row between wrap"><h3>Obligations</h3>
            {c.stage !== 'archived' && <Link className="btn btn-sm" to={`/lawyer/workflows?case=${c.case_id}&contract=${id}`}><Plus />Plan tasks</Link>}</div>
          <RunHistory caseId={c.case_id} contractId={id} />
        </section>
      </div>
      <aside className="col gap-12">
        <div className="card card-pad col gap-16"><h3>Decision history</h3>
          {c.history.slice().reverse().map((e, i) => <div className="small" key={i}>
            <b>{actions[e.action]}</b><p className="tiny muted">{e.by} · {fmtDateTime(e.at)}</p>
            {e.note && <p className="mt-4 prewrap">{e.note}</p>}
            {e.snapshot && <details className="mt-4"><summary>Terms at this step</summary>
              <p>{e.snapshot.title} · {e.snapshot.counterparty} · {e.snapshot.source_name} {e.snapshot.version && 'v' + e.snapshot.version}</p>
              <p>{e.snapshot.value} {e.snapshot.renewal && ` · ${e.snapshot.renewal} · ${e.snapshot.notice_days} days’ notice`}</p>
              {e.snapshot.reviewers?.map(uid => <p key={uid}>{member(uid)}</p>)}
            </details>}
          </div>)}
        </div>
        {c.stage !== 'archived' && decision('archive', 'Archive contract')}
      </aside>
    </div>
    {dialog === 'review' ? <TermsEditor contract={c} caseId={c.case_id} onClose={() => setDialog(null)} onSaved={saved} />
      : dialog && <Modal title={({ submit: 'Request approval', approve: 'Approve version', return: 'Request changes', file: 'Record execution', archive: 'Archive contract' })[dialog]}
        onClose={busy ? undefined : () => setDialog(null)} footer={<button className="btn btn-primary" onClick={submit}
          disabled={busy || (dialog === 'submit' && !reviewers.length) || (dialog === 'file' && !confirmed) || (['archive', 'return'].includes(dialog) && !note.trim())}>Confirm</button>}>
        <b>{c.source_name} {c.version && '· v' + c.version}</b>
        {dialog === 'submit' && <>
          <p className="small">Every selected team member must approve this version.</p>
          {team.error && <ErrorState error={team.error} onRetry={team.reload} />}
          {team.data?.map(t => <label className="row check" key={t.id}><input type="checkbox" checked={reviewers.includes(t.id)}
            onChange={e => setReviewers(e.target.checked ? [...reviewers, t.id] : reviewers.filter(uid => uid !== t.id))} />{t.name} · {t.role_label}</label>)}
        </>}
        {dialog === 'archive' && <p className="notice">Archiving is permanent and stops renewal alerts. Existing tasks remain on the case.</p>}
        {dialog === 'file' && <>
          <FileSelect label="Executed copy" caseId={c.case_id} value={copy} onChange={setCopy}
            placeholder={c.version ? 'Use the client signature receipt for this version' : 'Select a signed file'} />
          {copy && <FileLink id={copy} caseId={c.case_id}>Inspect executed copy</FileLink>}
          <label className="check row"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />I checked the signed copy against the approved terms and confirmed all required signatures.</label>
        </>}
        <Field label={['archive', 'return'].includes(dialog) ? 'Reason' : 'Internal note (optional)'}>
          <textarea className="textarea" rows={3} maxLength={2000} value={note} onChange={e => setNote(e.target.value)} /></Field>
      </Modal>}
  </div>
}
