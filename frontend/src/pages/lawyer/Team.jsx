/* Team & handovers: the practice's lawyers and support staff, client switch requests and handover history. */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ArrowRightLeft, Copy, Headset, Inbox, UserPlus, Users } from 'lucide-react'
import { Avatar, Empty, ErrorState, Field, Markdown, Modal, PageLoader, Segmented, Tabs, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { fmtDateTime, plural, timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const PREFER = { lawyer: 'another lawyer', support: 'the support team', any: 'someone else' }

/** What a handover moves, in words. */
export function movedText(m) {
  if (!m) return ''
  const bits = [
    m.messages ? plural(m.messages, 'message') : null,
    m.calls ? plural(m.calls, 'call') : null,
    m.cases ? plural(m.cases, 'case') : null,
    m.documents ? plural(m.documents, 'document') : null,
    m.tasks ? plural(m.tasks, 'open task') : null,
    m.events ? plural(m.events, 'calendar entry', 'calendar entries') : null,
  ].filter(Boolean)
  return bits.length ? bits.join(' · ') : 'No history yet'
}

/** Hand a client over to a colleague (lawyer or support staff), with everything that goes with them. */
export function HandoverModal({ clientId, request, onClose, onDone }) {
  const toast = useToast()
  const { data, error, loading } = useApi(`/clients/${clientId}/handover`)
  const [to, setTo] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const members = (data?.members || []).filter((m) => !request?.prefer || request.prefer === 'any'
    || (request.prefer === 'support' ? m.role === 'staff' : m.role === 'lawyer'))
  const list = members.length ? members : data?.members || []
  const submit = async () => {
    setBusy(true)
    try {
      const r = await api('/handovers', { method: 'POST', body: { client_id: clientId, to_user_id: to, note, request_id: request?.id || null } })
      toast(`Handed over to ${r.to?.name}`)
      onDone(r)
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <Modal wide title={`Hand over ${data?.client?.name || 'client'}`} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={!to || busy || !data?.can_hand_over} onClick={submit}>{busy && <span className="spinner" />}<ArrowRightLeft />Hand over</button></>}>
      {loading ? <PageLoader /> : error ? <ErrorState error={error} /> : (
        <div className="col gap-16">
          {request && (
            <div className="notice"><Inbox /><div><b>{data.client.name} asked to switch to {PREFER[request.prefer] || PREFER.any}.</b>{request.reason && <div className="small mt-4">“{request.reason}”</div>}</div></div>
          )}
          <div className="row gap-12">
            <div className="grow"><div className="label">Now handled by</div><b>{data.handler?.name || 'Nobody yet'}</b>{data.handler && <span className="badge" style={{ marginLeft: 6 }}>{data.handler.role_label}</span>}</div>
          </div>
          <div className="notice"><ArrowRight /><div><b>Everything moves together</b><div className="small mt-4">{movedText(data.counts)}. The conversation, call history, cases they lead, upcoming appointments and scheduled reminders go to the new handler. A handover brief is saved to each case file and to the client's memory.</div></div></div>
          {!data.can_hand_over && <p className="error-text">Only {data.handler?.name || 'the current handler'} or the practice owner can hand this client over.</p>}
          <Field label="Hand over to">
            {list.length === 0 ? <p className="small muted">Add a colleague on the Team page first.</p> : (
              <div className="col gap-8">
                {list.map((m) => (
                  <label key={m.id} className={`pick-row ${to === m.id ? 'on' : ''}`}>
                    <input type="radio" name="to" value={m.id} checked={to === m.id} onChange={() => setTo(m.id)} />
                    <Avatar name={m.name} initials={m.initials} size="sm" online={m.online} />
                    <div className="grow"><b className="small">{m.name}</b><div className="tiny muted">{m.role_label} · {plural(m.clients, 'client')}{m.online ? ' · online' : ''}</div></div>
                    {m.role === 'staff' && <Headset size={16} className="muted" />}
                  </label>
                ))}
              </div>
            )}
          </Field>
          <Field label="Note for your colleague" hint="What they should know first. Saved with the handover brief.">
            <textarea className="textarea" rows={3} maxLength={4000} value={note} onChange={(e) => setNote(e.target.value)}
              placeholder="e.g. Client prefers calls after 6 pm. Waiting for the bank memo before the next hearing." />
          </Field>
        </div>
      )}
    </Modal>
  )
}

function AddMemberModal({ onClose, onDone }) {
  const toast = useToast()
  const [f, setF] = useState({ full_name: '', email: '', phone: '', role: 'staff' })
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      const r = await api('/team', { method: 'POST', body: { ...f, phone: f.phone || null } })
      if (r.invite_link) setResult(r)
      else { toast('Colleague added'); onDone() }
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  if (result) {
    return (
      <Modal title="Colleague added" onClose={onDone} footer={<button className="btn btn-primary" onClick={onDone}>Done</button>}>
        <p>Share this link with {f.full_name} so they can set a password. It works for 7 days.</p>
        <div className="row"><input className="input mono" readOnly value={result.invite_link} onFocus={(e) => e.target.select()} />
          <button className="btn" onClick={() => { navigator.clipboard?.writeText(result.invite_link); toast('Link copied') }}><Copy />Copy</button></div>
      </Modal>
    )
  }
  return (
    <Modal title="Add a colleague" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !f.full_name || !f.email} onClick={save}>{busy && <span className="spinner" />}Add</button></>}>
      <Field label="Role"><Segmented value={f.role} onChange={(v) => setF({ ...f, role: v })} options={[{ value: 'staff', label: 'Support staff' }, { value: 'lawyer', label: 'Lawyer' }]} /></Field>
      <Field label="Full name"><input className="input" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
      <Field label="Email"><input className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
      <Field label="Mobile (optional)"><input className="input" type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
      <p className="tiny muted">Support staff work with your clients from the same workspace: messages, calls, cases, documents and the calendar. Hand clients to them, and back, at any time.</p>
    </Modal>
  )
}

function HandoverItem({ h, onOpen }) {
  return (
    <div className="list-item clickable" onClick={() => onOpen(h)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') onOpen(h) }}>
      <Avatar name={h.client?.name} initials={h.client?.initials} size="sm" />
      <div className="grow">
        <b className="small">{h.client?.name}</b>
        <div className="tiny muted row wrap gap-4">{h.from?.name || 'Office'} <ArrowRight size={12} /> {h.to?.name || PREFER[h.prefer] || 'someone else'}{h.status === 'cancelled' ? ' · declined' : ''}</div>
        {h.status === 'completed' && <div className="tiny subtle mt-4">{movedText(h.moved)}</div>}
      </div>
      <span className="tiny subtle nowrap">{timeAgo(h.completed_at || h.created_at)}</span>
    </div>
  )
}

export default function TeamPage() {
  const toast = useToast()
  const { isOwner } = useAuth()
  const [tab, setTab] = useState('team')
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState(null)
  const [handling, setHandling] = useState(null)
  const team = useApi('/team')
  const requests = useApi('/handovers', { query: { status: 'requested' } })
  const history = useApi('/handovers', { query: { status: 'completed' } })
  const reloadAll = () => { team.reload(); requests.reload(); history.reload() }
  useEvent('handover.updated', reloadAll)
  useEvent('presence.updated', () => team.reload())
  if (team.loading) return <div className="page"><PageLoader /></div>
  if (team.error) return <div className="page"><ErrorState error={team.error} onRetry={team.reload} /></div>
  const pending = requests.data || []
  const decline = async (h) => {
    try { await api(`/handovers/${h.id}/cancel`, { method: 'POST', body: { reason: null } }); toast('Request declined'); reloadAll() } catch (e) { toast(e.message, { error: true }) }
  }
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Team & handovers</h1><p>Move clients between lawyers and the support team without losing anything: messages, calls, cases, documents and context go with them.</p></div>
        {isOwner && <button className="btn btn-primary" onClick={() => setAdding(true)}><UserPlus />Add colleague</button>}
      </div>
      {pending.length > 0 && (
        <div className="card mb-16">
          <div className="card-head"><h3>Switch requests from clients</h3><span className="badge badge-solid">{pending.length}</span></div>
          <div className="list">
            {pending.map((h) => (
              <div key={h.id} className="list-item">
                <Avatar name={h.client?.name} initials={h.client?.initials} size="sm" />
                <div className="grow"><b className="small">{h.client?.name}</b> <span className="small muted">wants {PREFER[h.prefer] || PREFER.any} instead of {h.from?.name}</span>
                  {h.reason && <div className="tiny muted clamp-2">“{h.reason}”</div>}<div className="tiny subtle">{timeAgo(h.created_at)}</div></div>
                <button className="btn btn-sm btn-ghost" onClick={() => decline(h)}>Decline</button>
                <button className="btn btn-sm btn-primary" onClick={() => setHandling(h)}><ArrowRightLeft />Hand over</button>
              </div>
            ))}
          </div>
        </div>
      )}
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'team', label: 'Team' }, { value: 'history', label: 'Handover history' }]} />
      {tab === 'team' ? (
        <div className="card mt-16">
          {team.data.length <= 1 ? (
            <Empty icon={Users} title="It's just you for now" action={isOwner && <button className="btn btn-primary" onClick={() => setAdding(true)}><UserPlus />Add a colleague</button>}>
              Add a lawyer or a support-staff colleague, then hand clients over from the client page.
            </Empty>
          ) : (
            <div className="list">
              {team.data.map((m) => (
                <div key={m.id} className="list-item">
                  <Avatar name={m.name} initials={m.initials} size="sm" online={m.online} />
                  <div className="grow"><b className="small">{m.name}</b>{m.invited && <span className="badge" style={{ marginLeft: 6 }}>Invited</span>}<div className="tiny muted">{m.email}</div></div>
                  <span className="badge">{m.role_label}</span>
                  <span className="small muted nowrap" style={{ width: 90, textAlign: 'right' }}>{plural(m.clients, 'client')}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="card mt-16">
          {(history.data || []).length === 0 ? <Empty icon={ArrowRightLeft} title="No handovers yet">Open a client and choose “Hand over” to move them to a colleague.</Empty>
            : <div className="list">{history.data.map((h) => <HandoverItem key={h.id} h={h} onOpen={setOpen} />)}</div>}
        </div>
      )}
      {adding && <AddMemberModal onClose={() => setAdding(false)} onDone={() => { setAdding(false); team.reload() }} />}
      {handling && <HandoverModal clientId={handling.client.id} request={handling} onClose={() => setHandling(null)} onDone={() => { setHandling(null); reloadAll() }} />}
      {open && <HandoverDetail h={open} onClose={() => setOpen(null)} />}
    </div>
  )
}

export function HandoverDetail({ h, onClose }) {
  return (
    <Modal wide title={`Handover · ${h.client?.name}`} onClose={onClose}
      footer={<><Link className="btn" to={`/lawyer/clients/${h.client?.id}`} onClick={onClose}>Open client</Link><button className="btn btn-primary" onClick={onClose}>Close</button></>}>
      <p className="small muted">{h.from?.name} → {h.to?.name} · {fmtDateTime(h.completed_at || h.created_at)}</p>
      <p className="small">{movedText(h.moved)}</p>
      {h.note && <div className="notice"><ArrowRightLeft /><div><b>Note</b><div className="small mt-4 prewrap">{h.note}</div></div></div>}
      {h.summary && <div className="card card-pad mt-12"><Markdown text={h.summary} compact /></div>}
      {h.brief && (
        <details className="mt-12"><summary className="small strong" style={{ cursor: 'pointer' }}>Full handover brief</summary>
          <pre className="small prewrap mt-8" style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit' }}>{h.brief}</pre></details>
      )}
    </Modal>
  )
}
