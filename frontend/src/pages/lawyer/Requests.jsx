import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Check, Inbox, MapPin, MessageSquare, Phone, Users, X } from 'lucide-react'
import { Avatar, Empty, ErrorState, Field, Modal, PageLoader, Tabs, useToast } from '../../components/ui'
import { ConflictSearch, IntakeSummary } from '../../components/Intake'
import { api } from '../../lib/api'
import { timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const CONTACT = { chat: [MessageSquare, 'Prefers chat'], call: [Phone, 'Prefers a call'], in_person: [Users, 'Prefers to meet'] }

export default function Requests() {
  const toast = useToast()
  const navigate = useNavigate()
  const [tab, setTab] = useState('requested')
  const { data, error, loading, reload } = useApi('/engagements', { query: { status: tab } })
  const [accepting, setAccepting] = useState(null)
  const [declining, setDeclining] = useState(null)
  const [text, setText] = useState('')
  useEvent('engagement.updated', () => reload())

  const accept = async () => {
    try {
      await api(`/engagements/${accepting.id}/accept`, { method: 'POST', body: { message: text || null } })
      toast(`${accepting.client.name} is now your client`)
      setAccepting(null); setText(''); reload(); window.dispatchEvent(new Event('legalai:counts'))
    } catch (e) { toast(e.message, { error: true }) }
  }
  const decline = async () => {
    try {
      await api(`/engagements/${declining.id}/decline`, { method: 'POST', body: { reason: text || null } })
      toast('Request declined'); setDeclining(null); setText(''); reload(); window.dispatchEvent(new Event('legalai:counts'))
    } catch (e) { toast(e.message, { error: true }) }
  }

  return (
    <div className="page">
      <div className="page-head"><div><h1>Consultation requests</h1><p>People who found you in the directory and want your help.</p></div></div>
      <Tabs value={tab} onChange={setTab} tabs={[{ value: 'requested', label: 'New' }, { value: 'active', label: 'Accepted' }, { value: 'declined', label: 'Declined' }]} />
      <div className="mt-16">
        {error ? <ErrorState error={error} onRetry={reload} /> : loading ? <PageLoader /> : data.length === 0 ? (
          <div className="card"><Empty icon={Inbox} title={tab === 'requested' ? 'No new requests' : 'Nothing here'}>{tab === 'requested' ? 'New consultation requests from clients will appear here.' : ''}</Empty></div>
        ) : (
          <div className="col gap-12">
            {data.map((e) => {
              const [CIcon, clabel] = CONTACT[e.preferred_contact] || CONTACT.chat
              return (
                <div key={e.id} className="card card-pad">
                  <div className="row-top gap-16">
                    <Avatar name={e.client.name} initials={e.client.initials} size="lg" />
                    <div className="grow">
                      <div className="row between wrap gap-8">
                        <div><b style={{ fontSize: 16 }}>{e.client.name}</b><div className="small muted row gap-4"><MapPin size={13} />{e.client.district}, {e.client.state} · {timeAgo(e.created_at)}</div></div>
                        <div className="row wrap gap-4">{e.practice_area_label && <span className="badge">{e.practice_area_label}</span>}<span className="badge"><CIcon />{clabel}</span></div>
                      </div>
                      <h3 className="mt-12" style={{ fontSize: 16 }}>{e.subject}</h3>
                      {e.description && <p className="prewrap mt-4" style={{ color: 'var(--fg-2)' }}>{e.description}</p>}
                      <IntakeSummary intake={e.intake} />
                      {e.decline_reason && <p className="small muted mt-8">Reason: {e.decline_reason}</p>}
                      <div className="row wrap mt-16">
                        {tab === 'requested' && <>
                          <button className="btn btn-primary" onClick={() => { setText(`Hello ${e.client.name.split(' ')[0]}, I've accepted your request. Let's discuss your matter.`); setAccepting(e) }}><Check />Accept</button>
                          <button className="btn" onClick={() => { setText(''); setDeclining(e) }}><X />Decline</button>
                        </>}
                        <button className="btn btn-ghost" onClick={() => navigate('/lawyer/messages')}><MessageSquare />Open chat</button>
                        {tab === 'active' && <button className="btn btn-ghost" onClick={() => navigate(`/lawyer/clients/${e.client.id}`)}>Client details</button>}
                      </div>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
      {accepting && (
        <Modal title={`Accept ${accepting.client.name}`} onClose={() => setAccepting(null)} footer={<><button className="btn" onClick={() => setAccepting(null)}>Cancel</button><button className="btn btn-primary" onClick={accept}>Accept request</button></>}>
          <ConflictSearch request={accepting} />
          <Field label="Welcome message (optional)"><textarea className="textarea" rows={4} value={text} onChange={(x) => setText(x.target.value)} /></Field>
          <p className="tiny muted">They can then chat, call, share documents and book appointments with you.</p>
        </Modal>
      )}
      {declining && (
        <Modal title="Decline request" onClose={() => setDeclining(null)} footer={<><button className="btn" onClick={() => setDeclining(null)}>Cancel</button><button className="btn btn-danger" onClick={decline}>Decline</button></>}>
          <Field label="Reason (shared with the client, optional)" hint="e.g. Outside my area of practice - you may want a property lawyer."><textarea className="textarea" rows={3} value={text} onChange={(x) => setText(x.target.value)} /></Field>
        </Modal>
      )}
    </div>
  )
}
