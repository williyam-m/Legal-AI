import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight, ArrowRightLeft, BookOpen, Briefcase, CalendarCheck, CheckCircle2, Circle, Gavel, MessageSquare, Phone, Search, Users, Video,
} from 'lucide-react'
import { askLegalAI } from '../../components/AIChatBar'
import { useCalls } from '../../components/Calls'
import { Avatar, Empty, ErrorState, Field, Modal, PageLoader, ProgressBar, Segmented, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { addDays, dayKey, fmtDate, fmtDateTime, fmtTime, istToday, relativeDay, timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'
import { Agenda } from '../lawyer/LawyerHome'

export function ClientHome() {
  const { user } = useAuth()
  const { data, error, loading, reload } = useApi('/dashboard')
  useEvent('calendar.updated', () => reload())
  useEvent('case.updated', () => reload())
  useEvent('task.updated', () => reload())
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const s = data.stats
  const next = data.next_hearing
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Hello, {user.full_name.split(' ')[0]}</h1><p>Here's what's happening with your legal matters.</p></div>
        <Link to="/client/find-lawyer" className="btn btn-primary"><Search />Find a lawyer</Link>
      </div>
      {next && (
        <div className="card card-pad mb-16" style={{ background: 'var(--invert-bg)', color: 'var(--invert-fg)', borderColor: 'var(--invert-bg)' }}>
          <div className="row between wrap gap-12">
            <div className="row gap-16"><Gavel size={28} />
              <div><div className="tiny" style={{ opacity: 0.7 }}>Your next hearing · {relativeDay(next.starts_at)}</div><b style={{ fontSize: 18 }}>{fmtDateTime(next.starts_at)} IST</b>
                {next.client_must_attend != null && <div className="small">{next.client_must_attend ? 'You must attend' : 'Attendance optional'}</div>}
                <div className="small" style={{ opacity: 0.8 }}>{[next.case_title, next.location].filter(Boolean).join(' · ')}</div></div></div>
            <div className="row">
              <button className="btn" style={{ background: 'transparent', color: 'inherit', borderColor: 'currentColor' }} onClick={() => askLegalAI('What should I carry and expect at my next hearing?')}>What to expect</button>
              {next.case_id && <Link to={`/client/cases/${next.case_id}`} className="btn" style={{ background: 'var(--invert-fg)', color: 'var(--invert-bg)' }}>Open case</Link>}
            </div>
          </div>
        </div>
      )}
      <div className="grid-4">
        <Link to="/client/cases" className="stat stat-link"><span className="lbl">Active cases</span><span className="num">{s.active_cases}</span></Link>
        <Link to="/client/lawyers" className="stat stat-link"><span className="lbl">My lawyers</span><span className="num">{s.my_lawyers}</span></Link>
        <Link to="/client/messages" className="stat stat-link"><span className="lbl">Unread messages</span><span className="num">{data.unread_messages}</span></Link>
        <Link to="/client/tasks" className="stat stat-link"><span className="lbl">Things to do</span><span className="num">{s.things_to_do}</span></Link>
      </div>
      <div className="grid-2 mt-24" style={{ alignItems: 'start' }}>
        <div className="col gap-16">
          <div className="card">
            <div className="card-head"><h3>My cases</h3><Link to="/client/cases" className="btn btn-ghost btn-sm">All <ArrowRight /></Link></div>
            {data.cases.length === 0 ? (
              <Empty icon={Briefcase} title="No cases yet" action={<Link to="/client/find-lawyer" className="btn btn-sm">Find a lawyer</Link>}>When your lawyer opens a case for you, you'll follow every step here.</Empty>
            ) : (
              <div className="list">{data.cases.map((c) => (
                <Link key={c.id} to={`/client/cases/${c.id}`} className="list-item clickable">
                  <div className="grow"><b className="small ellipsis">{c.title}</b><div className="tiny muted">{c.stage_label} · step {c.stage_index} of {c.stage_count}</div><div className="mt-8"><ProgressBar value={c.progress} /></div></div>
                </Link>
              ))}</div>
            )}
          </div>
          <div className="card">
            <div className="card-head"><h3>Your to-do list</h3><Link to="/client/tasks" className="btn btn-ghost btn-sm">All <ArrowRight /></Link></div>
            {data.tasks.length === 0 ? <Empty icon={CheckCircle2} title="Nothing pending">Your lawyer will ask here if they need anything.</Empty> : (
              <div className="list">{data.tasks.map((t) => (
                <Link key={t.id} className="list-item clickable" to={t.case_id ? `/client/cases/${t.case_id}?tab=tasks` : '/client/tasks'}>
                  <Circle size={16} />
                  <div className="grow"><b className="small">{t.title}</b><div className="tiny muted">{t.case_title}{t.due_at ? ` · by ${fmtDateTime(t.due_at)}` : ''}{t.overdue ? ' · overdue' : ''}</div></div>
                  <ArrowRight size={16} className="muted" />
                </Link>
              ))}</div>
            )}
          </div>
        </div>
        <div className="col gap-16">
          <div className="card">
            <div className="card-head"><h3>Coming up</h3><Link to="/client/calendar" className="btn btn-ghost btn-sm">Calendar <ArrowRight /></Link></div>
            <Agenda items={data.upcoming} base="/client" />
          </div>
          <div className="card card-pad">
            <div className="row gap-12"><BookOpen /><div className="grow"><b>Know your rights</b><div className="small muted">Plain-language guides to Indian law.</div></div><Link to="/client/guides" className="btn btn-sm">Read</Link></div>
          </div>
        </div>
      </div>
    </div>
  )
}

function BookModal({ lawyer, onClose }) {
  const toast = useToast()
  const [day, setDay] = useState('')
  const { data } = useApi('/calendar/slots', { query: { lawyer_id: lawyer.id, day: day || undefined, count: day ? 16 : 12 } })
  const [slot, setSlot] = useState(null)
  const [mode, setMode] = useState(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const modes = data?.modes || ['call']
  const chosenMode = mode || modes[0]
  const days = Array.from({ length: 10 }, (_, i) => addDays(istToday(), i))
  const book = async () => {
    setBusy(true)
    try {
      await api('/calendar/book', { method: 'POST', body: { lawyer_id: lawyer.id, starts_at: slot, mode: chosenMode, note } })
      toast('Appointment booked'); onClose(true)
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  const grouped = (data?.slots || []).reduce((acc, s) => { (acc[dayKey(s)] ||= []).push(s); return acc }, {})
  const label = { call: 'Phone call', video: 'Video call', in_person: 'In person' }
  return (
    <Modal wide title={`Book a time with ${lawyer.name}`} onClose={() => onClose(false)} footer={<><button className="btn" onClick={() => onClose(false)}>Cancel</button><button className="btn btn-primary" disabled={!slot || busy} onClick={book}>{busy && <span className="spinner" />}{slot ? `Book ${fmtDate(slot)}, ${fmtTime(slot)}` : 'Choose a time'}</button></>}>
      <div className="row wrap gap-12">
        <Segmented value={chosenMode} onChange={setMode} options={modes.map((m) => ({ value: m, label: label[m] }))} />
        <span className="small muted">{data?.duration_minutes} minutes{data && !data.auto_confirm ? ' · the lawyer will confirm' : ''}</span>
      </div>
      <div className="chips">
        <button className={`chip ${!day ? 'on' : ''}`} onClick={() => { setDay(''); setSlot(null) }}>Soonest</button>
        {days.map((d) => <button key={dayKey(d)} className={`chip ${day === dayKey(d) ? 'on' : ''}`} onClick={() => { setDay(dayKey(d)); setSlot(null) }}>{relativeDay(d)}</button>)}
      </div>
      {!data ? <span className="spinner" /> : data.slots.length === 0 ? <p className="muted">No free times {day ? 'on this day' : 'soon'}. Try another day, or send a message.</p> : (
        Object.entries(grouped).map(([k, list]) => (
          <div key={k}><div className="label mb-8">{relativeDay(list[0])} · {fmtDate(list[0])}</div>
            <div className="slot-grid">{list.map((s) => <button key={s} className={`slot ${slot === s ? 'on' : ''}`} onClick={() => setSlot(s)}>{fmtTime(s)}</button>)}</div></div>
        ))
      )}
      <Field label="Anything to share before the meeting? (optional)"><input className="input" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
    </Modal>
  )
}

/** A client asks the practice to move their matter to another lawyer or to the support team. */
function SwitchModal({ lawyer, onClose }) {
  const toast = useToast()
  const [prefer, setPrefer] = useState('any')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setBusy(true)
    try {
      await api('/handovers/request', { method: 'POST', body: { lawyer_id: lawyer.id, prefer, reason } })
      toast('Request sent. The office will let you know.')
      onClose(true)
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <Modal title="Ask to switch" onClose={() => onClose(false)}
      footer={<><button className="btn" onClick={() => onClose(false)}>Cancel</button><button className="btn btn-primary" disabled={busy} onClick={submit}>{busy && <span className="spinner" />}Send request</button></>}>
      <p className="small muted">{lawyer.name}'s office will move your matter to a colleague. Your messages, documents, calls and case details all go with you, so you won't need to explain anything again.</p>
      <Field label="I'd like to talk to"><Segmented value={prefer} onChange={setPrefer} options={[{ value: 'any', label: 'Anyone available' }, { value: 'lawyer', label: 'Another lawyer' }, { value: 'support', label: 'Support team' }]} /></Field>
      <Field label="Reason (optional)"><textarea className="textarea" rows={3} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. I need help with payments and documents." /></Field>
    </Modal>
  )
}

export function MyLawyers() {
  const calls = useCalls()
  const navigate = useNavigate()
  const toast = useToast()
  const { data, error, loading, reload } = useApi('/engagements')
  const { data: convs } = useApi('/conversations')
  const [booking, setBooking] = useState(null)
  const [switching, setSwitching] = useState(null)
  const { data: switches, reload: reloadSwitches } = useApi('/handovers', { query: { status: 'requested' } })
  useEvent('engagement.updated', () => reload())
  useEvent('handover.updated', () => { reload(); reloadSwitches() })
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const convFor = (lawyerId) => convs?.find((c) => c.lawyer_id === lawyerId)
  const STATUS = { requested: 'Waiting for reply', active: 'Working together', declined: 'Declined', closed: 'Closed' }
  return (
    <div className="page">
      <div className="page-head"><div><h1>My lawyers</h1><p>Lawyers you've contacted and are working with.</p></div><Link to="/client/find-lawyer" className="btn btn-primary"><Search />Find a lawyer</Link></div>
      {data.length === 0 ? (
        <div className="card"><Empty icon={Users} title="No lawyers yet" action={<Link to="/client/find-lawyer" className="btn btn-primary">Find a lawyer in your district</Link>}>Send a consultation request to a lawyer to get started.</Empty></div>
      ) : (
        <div className="grid-2">
          {data.map((e) => {
            const conv = convFor(e.lawyer.id)
            return (
              <div key={e.id} className="card card-pad col gap-12">
                <div className="row gap-12">
                  <Avatar name={e.lawyer.name} initials={e.lawyer.initials} size="lg" online={conv?.other.online} />
                  <div className="grow">{e.lawyer.role === 'staff' ? <b>{e.lawyer.name}</b> : <Link to={`/client/find-lawyer/${e.lawyer.slug}`}><b>{e.lawyer.name}</b></Link>}<div className="small muted ellipsis">{e.lawyer.role === 'staff' ? 'Support team' : e.lawyer.headline}</div></div>
                  <span className={`badge ${e.status === 'active' ? 'badge-solid' : ''}`}>{STATUS[e.status]}</span>
                </div>
                <div className="small"><b>{e.subject}</b>{e.practice_area_label && <span className="muted"> · {e.practice_area_label}</span>}<div className="tiny muted">Sent {timeAgo(e.created_at)}</div></div>
                {e.decline_reason && <p className="small muted">“{e.decline_reason}”</p>}
                <div className="row wrap">
                  {conv && <button className="btn btn-sm" onClick={() => navigate(`/client/messages?c=${conv.id}`)}><MessageSquare />Message</button>}
                  {conv && e.status !== 'declined' && <button className="btn btn-sm" onClick={() => calls.start(conv.id)}><Phone />Call</button>}
                  {conv && e.status === 'active' && <button className="btn btn-sm" onClick={() => calls.start(conv.id, { video: true })}><Video />Video</button>}
                  {e.status === 'active' && <button className="btn btn-sm btn-primary" onClick={() => setBooking(e.lawyer)}><CalendarCheck />Book a meeting</button>}
                  {e.status === 'requested' && <button className="btn btn-sm btn-ghost" onClick={async () => { await api(`/engagements/${e.id}/withdraw`, { method: 'POST' }); toast('Request withdrawn'); reload() }}>Withdraw</button>}
                  {e.status === 'active' && !(switches || []).some((h) => h.from?.id === e.lawyer.id) && <button className="btn btn-sm btn-ghost" onClick={() => setSwitching(e.lawyer)}><ArrowRightLeft />Ask to switch</button>}
                </div>
                {(switches || []).filter((h) => h.from?.id === e.lawyer.id).map((h) => (
                  <div key={h.id} className="notice"><ArrowRightLeft /><div className="grow small">You asked to switch to {h.prefer === 'support' ? 'the support team' : h.prefer === 'lawyer' ? 'another lawyer' : 'someone else'}. The office will let you know.</div>
                    <button className="btn btn-ghost btn-sm" onClick={async () => { await api(`/handovers/${h.id}/cancel`, { method: 'POST', body: {} }); reloadSwitches() }}>Cancel</button></div>
                ))}
              </div>
            )
          })}
        </div>
      )}
      {booking && <BookModal lawyer={booking} onClose={(done) => { setBooking(null); if (done) navigate('/client/calendar') }} />}
      {switching && <SwitchModal lawyer={switching} onClose={(done) => { setSwitching(null); if (done) reloadSwitches() }} />}
    </div>
  )
}
