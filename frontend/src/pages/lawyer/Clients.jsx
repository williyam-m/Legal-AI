import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRightLeft, Briefcase, Copy, Mail, MapPin, MessageSquare, Phone, Plus, Search, UserPlus, Users, Video } from 'lucide-react'
import { useCalls } from '../../components/Calls'
import { DocumentList, UploadZone } from '../../components/Documents'
import { StateDistrictFields } from '../../components/LocationPicker'
import { Avatar, Empty, ErrorState, Field, Modal, PageLoader, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { fmtDate, fmtDateTime, timeAgo } from '../../lib/format'
import { useApi, useCatalog, useDebounced } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'
import { NewCaseModal } from '../shared/Cases'
import { HandoverDetail, HandoverModal, movedText } from './Team'

function AddClientModal({ onClose, onDone }) {
  const toast = useToast()
  const catalog = useCatalog()
  const [f, setF] = useState({ full_name: '', email: '', phone: '', preferred_language: 'en', state: 'Tamil Nadu', district: 'Chennai', practice_area: '', subject: '', notes: '' })
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (p) => setF((x) => ({ ...x, ...p }))
  const save = async () => {
    setBusy(true)
    try {
      const r = await api('/clients', { method: 'POST', body: { ...f, phone: f.phone || null, practice_area: f.practice_area || null, subject: f.subject || null, notes: f.notes || null } })
      if (r.invite_link) setResult(r)
      else { toast('Client added'); onDone(r.client_id) }
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  if (result) {
    return (
      <Modal title="Client added" onClose={() => onDone(result.client_id)} footer={<button className="btn btn-primary" onClick={() => onDone(result.client_id)}>Done</button>}>
        <p>Share this link with {f.full_name} so they can set a password and see their case. It works for 7 days.</p>
        <div className="row"><input className="input mono" readOnly value={result.invite_link} onFocus={(e) => e.target.select()} />
          <button className="btn" onClick={() => { navigator.clipboard?.writeText(result.invite_link); toast('Link copied') }}><Copy />Copy</button></div>
      </Modal>
    )
  }
  return (
    <Modal wide title="Add a client" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !f.full_name || !f.email} onClick={save}>{busy && <span className="spinner" />}Add client</button></>}>
      <div className="grid-2">
        <Field label="Full name"><input className="input" value={f.full_name} onChange={(e) => set({ full_name: e.target.value })} /></Field>
        <Field label="Email"><input className="input" type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} /></Field>
        <Field label="Mobile (optional)"><input className="input" type="tel" value={f.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
        <Field label="Language"><select className="select" value={f.preferred_language} onChange={(e) => set({ preferred_language: e.target.value })}>{catalog?.languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}</select></Field>
      </div>
      <StateDistrictFields state={f.state} district={f.district} onChange={(v) => set(v)} />
      <div className="grid-2">
        <Field label="Matter (optional)"><input className="input" placeholder="e.g. Property partition" value={f.subject} onChange={(e) => set({ subject: e.target.value })} /></Field>
        <Field label="Area of law"><select className="select" value={f.practice_area} onChange={(e) => set({ practice_area: e.target.value })}><option value="">-</option>{catalog?.practice_areas.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}</select></Field>
      </div>
      <p className="tiny muted">New clients get an invitation link to set their own password. Existing Legal AI users are linked to your practice straight away.</p>
    </Modal>
  )
}

export function ClientsList() {
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const dq = useDebounced(q, 300)
  const [adding, setAdding] = useState(false)
  const { data, error, loading, reload } = useApi('/clients', { query: { q: dq } })
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Clients</h1><p>Everyone you're working with, with their cases and next dates.</p></div>
        <button className="btn btn-primary" onClick={() => setAdding(true)}><UserPlus />Add client</button>
      </div>
      <div className="input-icon mb-16" style={{ maxWidth: 360 }}><Search /><input className="input" placeholder="Search by name or email" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      {error ? <ErrorState error={error} onRetry={reload} /> : loading && !data ? <PageLoader /> : data.length === 0 ? (
        <div className="card"><Empty icon={Users} title="No clients yet" action={<button className="btn btn-primary" onClick={() => setAdding(true)}><UserPlus />Add your first client</button>}>Accept a consultation request, or add a client you already work with.</Empty></div>
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Client</th><th>Open cases</th><th>Next hearing</th><th>Waiting on them</th><th /></tr></thead>
            <tbody>
              {data.map((c) => (
                <tr key={c.id} className="clickable" onClick={() => navigate(`/lawyer/clients/${c.id}`)}>
                  <td><div className="row gap-12"><Avatar name={c.name} initials={c.initials} size="sm" online={c.online} /><div><b>{c.name}</b>{c.invited && <span className="badge" style={{ marginLeft: 6 }}>Invited</span>}<div className="tiny muted">{c.district} · {c.phone || c.email}</div></div></div></td>
                  <td>{c.open_cases}</td>
                  <td className="small">{c.next_hearing ? fmtDateTime(c.next_hearing) : <span className="muted">-</span>}</td>
                  <td>{c.pending_tasks ? <span className="badge">{c.pending_tasks} item{c.pending_tasks > 1 ? 's' : ''}</span> : <span className="muted small">-</span>}</td>
                  <td style={{ textAlign: 'right' }}>{c.conversation_id && <Link onClick={(e) => e.stopPropagation()} to={`/lawyer/messages?c=${c.conversation_id}`} className="btn btn-ghost btn-sm"><MessageSquare />Message</Link>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {adding && <AddClientModal onClose={() => setAdding(false)} onDone={(id) => { setAdding(false); navigate(`/lawyer/clients/${id}`) }} />}
    </div>
  )
}

export function ClientDetail() {
  const { clientId } = useParams()
  const toast = useToast()
  const calls = useCalls()
  const { data: c, error, loading, reload } = useApi(`/clients/${clientId}`)
  const { data: docs, reload: reloadDocs } = useApi('/documents', { query: { client_id: clientId } })
  const [newCase, setNewCase] = useState(false)
  const [handover, setHandover] = useState(null) // {} or a client's switch request
  const [openHandover, setOpenHandover] = useState(null)
  const { data: handovers, reload: reloadHandovers } = useApi('/handovers', { query: { client_id: clientId } })
  useEvent('handover.updated', (h) => { if (h.client_id === clientId) { reload(); reloadHandovers() } })
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  return (
    <div className="page">
      <Link to="/lawyer/clients" className="btn btn-ghost btn-sm mb-16"><ArrowLeft />All clients</Link>
      <div className="page-head">
        <div className="row gap-16" style={{ minWidth: 0 }}>
          <Avatar name={c.name} initials={c.initials} size="lg" online={c.online} />
          <div className="grow"><h1>{c.name}</h1>
            <p className="row wrap gap-12"><span className="row gap-4 grow-text"><Mail size={14} />{c.email}</span>{c.phone && <span className="row gap-4"><Phone size={14} />{c.phone}</span>}<span className="row gap-4"><MapPin size={14} />{c.district}, {c.state}</span></p></div>
        </div>
        <div className="row wrap">
          {c.conversation_id && <><Link to={`/lawyer/messages?c=${c.conversation_id}`} className="btn"><MessageSquare />Message</Link><button className="btn" onClick={() => calls.start(c.conversation_id)}><Phone />Call</button><button className="btn" onClick={() => calls.start(c.conversation_id, { video: true })}><Video />Video</button></>}
          <button className="btn" onClick={() => setHandover({})}><ArrowRightLeft />Hand over</button>
          <button className="btn btn-primary" onClick={() => setNewCase(true)}><Plus />New case</button>
        </div>
      </div>
      {c.handler && c.handler.id !== c.viewer_id && (
        <div className="notice mb-16"><Users /><div>Handled by <b>{c.handler.name}</b> ({c.handler.role_label}). Conversations, calls and reminders go to them.</div></div>
      )}
      {(handovers || []).filter((h) => h.status === 'requested').map((h) => (
        <div key={h.id} className="notice strong mb-16"><ArrowRightLeft /><div className="grow"><b>{c.name.split(' ')[0]} asked to switch to {h.prefer === 'support' ? 'the support team' : h.prefer === 'lawyer' ? 'another lawyer' : 'someone else'}.</b>{h.reason && <div className="small mt-4">“{h.reason}”</div>}</div>
          <button className="btn btn-sm btn-primary" onClick={() => setHandover(h)}>Hand over</button></div>
      ))}
      {c.invite_link && (
        <div className="notice mb-16"><Mail /><div className="grow">{c.name.split(' ')[0]} hasn't set up their account yet. Share their invitation link:
          <div className="row mt-8"><input className="input mono" readOnly value={c.invite_link} onFocus={(e) => e.target.select()} /><button className="btn btn-sm" onClick={() => { navigator.clipboard?.writeText(c.invite_link); toast('Link copied') }}><Copy />Copy</button></div></div></div>
      )}
      <div className="grid-2" style={{ gridTemplateColumns: 'minmax(0, 1.4fr) minmax(0, 1fr)', alignItems: 'start' }}>
        <div className="col gap-16">
          <div className="card">
            <div className="card-head"><h3>Cases</h3></div>
            {c.cases.length === 0 ? <Empty icon={Briefcase} title="No cases yet" action={<button className="btn btn-sm" onClick={() => setNewCase(true)}>Open a case</button>} /> : (
              <div className="list">{c.cases.map((k) => (
                <Link key={k.id} to={`/lawyer/cases/${k.id}`} className="list-item clickable">
                  <div className="grow"><b className="ellipsis">{k.title}</b><div className="small muted">{k.case_type_label} · {k.stage_label}{k.status !== 'open' ? ` · ${k.status === 'closed' ? 'Closed' : 'On hold'}` : ''}</div></div>
                  {k.next_hearing && <span className="small nowrap">{fmtDateTime(k.next_hearing.starts_at)}</span>}
                </Link>
              ))}</div>
            )}
          </div>
          <div className="card">
            <div className="card-head"><h3>Documents</h3></div>
            <div className="card-body"><UploadZone target={{ client_id: clientId }} onUploaded={reloadDocs} compact /></div>
            <DocumentList docs={docs} onChanged={reloadDocs} />
          </div>
        </div>
        <div className="col gap-16">
        <div className="card">
          <div className="card-head"><h3>Engagements</h3></div>
          <div className="list">{c.engagements.map((e) => (
            <div key={e.id} className="card-body">
              <div className="row between"><b className="small">{e.subject}</b><span className="badge">{e.status === 'active' ? 'Active' : e.status === 'requested' ? 'Requested' : e.status.charAt(0).toUpperCase() + e.status.slice(1)}</span></div>
              {e.description && <p className="small muted mt-4 clamp-3">{e.description}</p>}
              <p className="tiny subtle mt-4">Since {fmtDate(e.created_at)}</p>
              {e.status === 'active' && <button className="btn btn-ghost btn-sm mt-8" onClick={async () => { await api(`/engagements/${e.id}/close`, { method: 'POST' }); reload() }}>Close engagement</button>}
            </div>
          ))}</div>
        </div>
        <div className="card">
          <div className="card-head"><h3>Handovers</h3><button className="btn btn-ghost btn-sm" onClick={() => setHandover({})}><ArrowRightLeft />Hand over</button></div>
          {(handovers || []).filter((h) => h.status === 'completed').length === 0 ? <p className="small muted card-body">Not handed over yet. Everything moves with the client when you do.</p> : (
            <div className="list">{handovers.filter((h) => h.status === 'completed').map((h) => (
              <div key={h.id} className="list-item clickable" onClick={() => setOpenHandover(h)}>
                <div className="grow"><b className="small">{h.from?.name} → {h.to?.name}</b><div className="tiny muted">{movedText(h.moved)}</div></div>
                <span className="tiny subtle nowrap">{timeAgo(h.completed_at)}</span>
              </div>
            ))}</div>
          )}
        </div>
        </div>
      </div>
      {newCase && <NewCaseModal clientId={clientId} onClose={() => setNewCase(false)} />}
      {handover && <HandoverModal clientId={clientId} request={handover.id ? handover : null} onClose={() => setHandover(null)} onDone={() => { setHandover(null); reload(); reloadHandovers() }} />}
      {openHandover && <HandoverDetail h={openHandover} onClose={() => setOpenHandover(null)} />}
    </div>
  )
}
