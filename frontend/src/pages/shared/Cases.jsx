import { lazy, Suspense, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Briefcase, Gavel, Plus, Search } from 'lucide-react'
import { Empty, ErrorState, Field, Modal, PageLoader, ProgressBar, Segmented, StageBar, Tabs, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { fmtDateTime, untilText } from '../../lib/format'
import { useApi, useCatalog, useDebounced } from '../../lib/hooks'

const Docket = lazy(() => import('../lawyer/Docket'))
const CaseBoard = lazy(() => import('../lawyer/CaseBoard'))

export function NewCaseModal({ onClose, clientId }) {
  const toast = useToast()
  const navigate = useNavigate()
  const catalog = useCatalog()
  const { data: clients } = useApi('/clients')
  const [f, setF] = useState({ client_id: clientId || '', title: '', area: '', case_type: '', stage: '', case_number: '', court_name: '', opposing_party: '', description: '' })
  const [busy, setBusy] = useState(false)
  const set = (p) => setF((x) => ({ ...x, ...p }))
  const types = catalog?.case_types.filter((t) => !f.area || t.practice_area === f.area) || []
  const type = catalog?.case_types.find((t) => t.key === f.case_type)
  const stages = type ? catalog.tracks[type.track].stages : []
  const save = async () => {
    setBusy(true)
    try {
      const c = await api('/cases', { method: 'POST', body: { client_id: f.client_id, title: f.title, case_type: f.case_type, stage: f.stage || null, case_number: f.case_number || null, court_name: f.court_name || null, opposing_party: f.opposing_party || null, description: f.description || null } })
      toast('Case opened'); navigate(`/lawyer/cases/${c.id}`)
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <Modal wide title="Open a new case" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !f.client_id || !f.case_type || f.title.trim().length < 3} onClick={save}>{busy && <span className="spinner" />}Open case</button></>}>
      <div className="grid-2">
        <Field label="Client">
          <select className="select" value={f.client_id} onChange={(e) => set({ client_id: e.target.value })}>
            <option value="">Choose a client</option>
            {clients?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <Field label="Title"><input className="input" placeholder="e.g. Ravi Kumar v. Suresh Traders" value={f.title} onChange={(e) => set({ title: e.target.value })} /></Field>
        <Field label="Area of law">
          <select className="select" value={f.area} onChange={(e) => set({ area: e.target.value, case_type: '', stage: '' })}>
            <option value="">All areas</option>
            {catalog?.practice_areas.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
        </Field>
        <Field label="Type of case">
          <select className="select" value={f.case_type} onChange={(e) => {
            const t = catalog.case_types.find((x) => x.key === e.target.value)
            set({ case_type: e.target.value, stage: t ? catalog.tracks[t.track].stages[0].key : '' })
          }}>
            <option value="">Choose a type</option>
            {types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
        </Field>
      </div>
      {type && (
        <Field label="Current stage" hint="Clients see each stage explained in simple words.">
          <select className="select" value={f.stage} onChange={(e) => set({ stage: e.target.value })}>
            {stages.map((s, i) => <option key={s.key} value={s.key}>{i + 1}. {s.label}</option>)}
          </select>
        </Field>
      )}
      <div className="grid-2">
        <Field label="Case number (optional)"><input className="input" value={f.case_number} onChange={(e) => set({ case_number: e.target.value })} /></Field>
        <Field label="Court (optional)"><input className="input" value={f.court_name} onChange={(e) => set({ court_name: e.target.value })} /></Field>
      </div>
      <Field label="Opposite party (optional)"><input className="input" value={f.opposing_party} onChange={(e) => set({ opposing_party: e.target.value })} /></Field>
      <Field label="Background (optional)"><textarea className="textarea" rows={3} value={f.description} onChange={(e) => set({ description: e.target.value })} /></Field>
    </Modal>
  )
}

export default function Cases() {
  const { isLawyer } = useAuth()
  const catalog = useCatalog()
  const [params, setParams] = useSearchParams()
  const docket = isLawyer && params.get('view') === 'docket'
  const board = isLawyer && params.get('view') === 'board'
  const [status, setStatus] = useState('active')
  const [area, setArea] = useState('')
  const [q, setQ] = useState('')
  const [creating, setCreating] = useState(params.get('new') === '1')
  const dq = useDebounced(q, 300)
  const { data, error, reload } = useApi(board || docket ? null : '/cases', { query: { status: status === 'all' ? undefined : status, practice_area: area, q: dq } })
  const base = isLawyer ? '/lawyer' : '/client'

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>{isLawyer ? 'Cases' : 'My cases'}</h1><p>{isLawyer ? 'Every matter in your practice, with its stage and next date.' : 'Follow each step of your matters.'}</p></div>
        {isLawyer && <button className="btn btn-primary" onClick={() => setCreating(true)}><Plus />New case</button>}
      </div>
      {isLawyer && <div className="mb-16"><Tabs value={docket ? 'docket' : board ? 'board' : 'list'} onChange={v => setParams(v === 'list' ? {} : { view: v })}
        tabs={[{ value: 'list', label: 'All matters' }, { value: 'board', label: 'Stage board' }, { value: 'docket', label: 'Court docket' }]} /></div>}
      {board || docket ? <Suspense fallback={<PageLoader />}>{docket ? <Docket /> : <CaseBoard catalog={catalog} />}</Suspense> : <>
      <div className="row wrap gap-12 mb-16">
        <Segmented value={status} onChange={setStatus} options={[{ value: 'active', label: 'Active' }, { value: 'closed', label: 'Closed' }, { value: 'all', label: 'All' }]} />
        {isLawyer && (
          <>
            <div className="input-icon" style={{ flex: '1 1 240px', maxWidth: 360 }}><Search /><input className="input" placeholder="Search by title, number, client or party" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <select className="select" style={{ width: 220 }} value={area} onChange={(e) => setArea(e.target.value)}>
              <option value="">All areas</option>
              {catalog?.practice_areas.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
            </select>
          </>
        )}
      </div>
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <PageLoader /> : data.length === 0 ? (
        <div className="card"><Empty icon={Briefcase} title={status === 'closed' ? 'No closed cases' : 'No cases yet'}
          action={isLawyer ? <button className="btn btn-primary" onClick={() => setCreating(true)}><Plus />Open a case</button> : <Link to="/client/find-lawyer" className="btn">Find a lawyer</Link>}>
          {isLawyer ? 'Open a case for a client to track stages, hearings and documents.' : 'When your lawyer opens a case for you, it shows up here.'}
        </Empty></div>
      ) : (
        <div className="grid-2">
          {data.map((c) => {
            const other = isLawyer ? c.client : c.lawyer
            return (
              <Link key={c.id} to={`${base}/cases/${c.id}`} className="card card-pad card-link col gap-12">
                <div className="row between gap-8">
                  <span className="tiny muted ellipsis">{c.case_type_label}{c.case_number ? ` · ${c.case_number}` : ''}</span>
                  {c.status !== 'open' ? <span className="badge">{c.status === 'closed' ? 'Closed' : 'On hold'}</span> : c.priority === 'high' && isLawyer ? <span className="badge badge-solid">High</span> : null}
                </div>
                <h3 style={{ fontSize: 16.5 }} className="clamp-2">{c.title}</h3>
                <div>
                  <div className="row between small mb-8"><span><b>{c.stage_label}</b></span><span className="muted">Step {c.stage_index}/{c.stage_count}</span></div>
                  {c.stage_count <= 14 ? <StageBar stages={Array.from({ length: c.stage_count }, (_, i) => ({ key: i, label: '', state: c.status === 'closed' || i < c.stage_index - 1 ? 'done' : i === c.stage_index - 1 ? 'current' : '' }))} /> : <ProgressBar value={c.progress} />}
                </div>
                <div className="row between small" style={{ marginTop: 'auto' }}>
                  <span className="muted ellipsis">{isLawyer ? 'Client' : 'Lawyer'}: {other?.name}</span>
                  {c.next_hearing_at && <span className="row gap-4 nowrap"><Gavel size={14} />{fmtDateTime(c.next_hearing_at)} · {untilText(c.next_hearing_at)}</span>}
                </div>
              </Link>
            )
          })}
        </div>
      )}
      </>}
      {creating && <NewCaseModal onClose={() => setCreating(false)} />}
    </div>
  )
}
