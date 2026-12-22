import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, BadgeCheck, Briefcase, Building2, CalendarCheck, Gavel, Languages, MapPin, MessageSquare, Star,
} from 'lucide-react'
import { Avatar, ErrorState, Field, Modal, PageLoader, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { fmtDate, inr } from '../../lib/format'
import { useApi, useCatalog } from '../../lib/hooks'

import { IntakeFields } from '../../components/Intake'

function RequestModal({ lawyer, onClose, onDone }) {
  const catalog = useCatalog()
  const toast = useToast()
  const [f, setF] = useState({ intake: null, subject: '', description: '', practice_area: lawyer.practice_areas[0]?.key || '', preferred_contact: 'chat' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async () => {
    setBusy(true); setError('')
    try {
      await api('/engagements', { method: 'POST', body: { lawyer_id: lawyer.id, ...f } })
      toast(`Request sent to ${lawyer.name}`)
      onDone()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return (
    <Modal title={`Request a consultation with ${lawyer.name}`} onClose={onClose} footer={(
      <>
        <button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" disabled={busy || f.subject.trim().length < 3 || !!(f.intake && f.intake.goal.trim().length < 2)} onClick={submit}>{busy && <span className="spinner" />}Send request</button>
      </>
    )}>
      <Field label="What do you need help with?">
        <input className="input" maxLength={160} placeholder="e.g. My cheque of ₹2 lakh bounced" value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
      </Field>
      <Field label="Area of law">
        <select className="select" value={f.practice_area} onChange={(e) => setF({ ...f, practice_area: e.target.value })}>
          <option value="">Not sure</option>
          {catalog?.practice_areas.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
        </select>
      </Field>
      <Field label="Tell the lawyer a little more" hint="Key dates, who is involved and what you want to achieve. Don't share passwords or full Aadhaar numbers.">
        <textarea className="textarea" rows={5} maxLength={4000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
      </Field>
      <IntakeFields value={f.intake} onChange={intake => setF({ ...f, intake })} />
      <Field label="How would you like to talk?">
        <select className="select" value={f.preferred_contact} onChange={(e) => setF({ ...f, preferred_contact: e.target.value })}>
          <option value="chat">Chat in the app</option><option value="call">Phone call</option><option value="in_person">Meet in person</option>
        </select>
      </Field>
      {error && <span className="error-text">{error}</span>}
    </Modal>
  )
}

function ReviewModal({ lawyer, onClose, onDone }) {
  const [rating, setRating] = useState(5)
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Modal title="Rate your experience" onClose={onClose} footer={(
      <><button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" disabled={busy} onClick={async () => { setBusy(true); try { await api(`/lawyers/${lawyer.slug}/reviews`, { method: 'POST', body: { rating, comment } }); onDone() } finally { setBusy(false) } }}>Submit</button></>
    )}>
      <div className="row gap-4">
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} className="btn btn-ghost btn-icon" onClick={() => setRating(n)} aria-label={`${n} stars`}>
            <Star style={{ fill: n <= rating ? 'currentColor' : 'none' }} />
          </button>
        ))}
      </div>
      <textarea className="textarea" placeholder="What went well? (optional)" value={comment} onChange={(e) => setComment(e.target.value)} />
    </Modal>
  )
}

export default function LawyerProfile({ backTo = '/lawyers' }) {
  const { slug } = useParams()
  const { user } = useAuth()
  const navigate = useNavigate()
  const { data: l, error, loading, reload } = useApi(`/lawyers/${slug}`)
  const [modal, setModal] = useState(null)
  if (loading) return <div className="container" style={{ padding: 40 }}><PageLoader /></div>
  if (error) return <div className="container"><ErrorState error={error} onRetry={reload} /></div>

  const signedInClient = user?.role === 'client'
  const status = l.engagement?.status
  const action = () => {
    if (!user) { navigate(`/signup?role=client&next=${encodeURIComponent(`/client/find-lawyer/${slug}`)}`); return }
    if (status === 'active' || status === 'requested') { navigate('/client/messages'); return }
    setModal('request')
  }

  return (
    <div className={user ? 'page' : 'container'} style={user ? undefined : { padding: '32px 0 80px' }}>
      <Link to={backTo} className="btn btn-ghost btn-sm mb-16"><ArrowLeft />All lawyers</Link>
      <div className="grid-3" style={{ gridTemplateColumns: 'minmax(0, 2fr) minmax(280px, 1fr)', alignItems: 'start' }}>
        <div className="col gap-16">
          <div className="card card-pad">
            <div className="row-top gap-16">
              <Avatar name={l.name} initials={l.initials} size="xl" online={l.online} />
              <div className="grow">
                <div className="row gap-4"><h1 style={{ fontSize: 26 }}>{l.name}</h1>{l.verified && <BadgeCheck aria-label="Verified" />}</div>
                <p className="muted mt-4">{l.headline}</p>
                <div className="row wrap mt-12 gap-12 small">
                  <span className="rating"><Star />{l.rating ? l.rating.toFixed(1) : 'New'} <span className="muted" style={{ fontWeight: 400 }}>({l.rating_count} reviews)</span></span>
                  <span className="row gap-4 muted"><MapPin size={14} />{l.city || l.district}, {l.state}</span>
                  {l.years_of_practice != null && <span className="row gap-4 muted"><Briefcase size={14} />{l.years_of_practice} years</span>}
                  <span className="row gap-4 muted"><span className={`dot ${l.online ? 'on' : ''}`} />{l.online ? 'Online now' : 'Offline'}</span>
                </div>
              </div>
            </div>
          </div>
          {l.bio && <div className="card card-pad"><h3 className="mb-8">About</h3><p className="prewrap" style={{ color: 'var(--fg-2)', lineHeight: 1.7 }}>{l.bio}</p></div>}
          <div className="card card-pad">
            <h3 className="mb-16">Practice</h3>
            <dl className="kv">
              <dt>Areas of law</dt><dd><div className="chips">{l.practice_areas.map((p) => <span key={p.key} className="badge badge-soft">{p.label}</span>)}</div></dd>
              <dt>Courts</dt><dd className="col gap-4">{l.courts.map((c) => <span key={c} className="row gap-4"><Gavel size={14} />{c}</span>)}</dd>
              <dt>Languages</dt><dd className="row gap-4"><Languages size={14} />{l.languages.map((x) => x.label).join(', ')}</dd>
              {l.bar_council && <><dt>Enrolment</dt><dd>{l.bar_council}{l.enrolment_number ? ` · ${l.enrolment_number}` : ''}{l.enrolment_year ? ` · since ${l.enrolment_year}` : ''}</dd></>}
              {l.practice && <><dt>Chambers</dt><dd className="row gap-4"><Building2 size={14} />{l.practice.name}</dd></>}
              {l.office_address && <><dt>Office</dt><dd>{l.office_address}</dd></>}
            </dl>
          </div>
          <div className="card">
            <div className="card-head"><h3>Reviews</h3>{l.can_review && <button className="btn btn-sm" onClick={() => setModal('review')}>Write a review</button>}</div>
            {l.reviews.length === 0
              ? <p className="muted small card-body">{l.rating_count ? `Rated ${l.rating.toFixed(1)} by ${l.rating_count} clients.` : 'No reviews yet.'}</p>
              : <div className="list">{l.reviews.map((r, i) => (
                <div key={i} className="card-body">
                  <div className="row between"><b className="small">{r.author}</b><span className="rating small"><Star />{r.rating}</span></div>
                  {r.comment && <p className="small mt-4" style={{ color: 'var(--fg-2)' }}>{r.comment}</p>}
                  <p className="tiny subtle mt-4">{fmtDate(r.created_at)}</p>
                </div>
              ))}</div>}
          </div>
        </div>
        <aside className="card card-pad col gap-12" style={{ position: 'sticky', top: 84 }}>
          <div>
            <div className="tiny muted">Consultation fee</div>
            <div style={{ fontSize: 28, fontWeight: 600, letterSpacing: '-0.03em' }}>{l.consultation_fee != null ? inr(l.consultation_fee) : 'On request'}</div>
            {l.fee_note && <p className="small muted mt-4">{l.fee_note}</p>}
          </div>
          {user?.role === 'lawyer' ? (
            <p className="small muted">This is how clients see this profile.</p>
          ) : !l.accepting_clients && !status ? (
            <div className="notice">Not taking new clients right now.</div>
          ) : (
            <button className="btn btn-primary btn-lg btn-block" onClick={action}>
              {status === 'active' ? <><MessageSquare />Message</> : status === 'requested' ? <><MessageSquare />Request sent · Open chat</> : <><CalendarCheck />Request a consultation</>}
            </button>
          )}
          {!signedInClient && !user && <p className="tiny muted">You'll create a free account first. It takes a minute.</p>}
          <p className="tiny muted">Legal AI does not charge you to contact a lawyer. Fees are agreed directly with the advocate.</p>
        </aside>
      </div>
      {modal === 'request' && <RequestModal lawyer={l} onClose={() => setModal(null)} onDone={() => { setModal(null); reload(); window.dispatchEvent(new Event('legalai:counts')) }} />}
      {modal === 'review' && <ReviewModal lawyer={l} onClose={() => setModal(null)} onDone={() => { setModal(null); reload() }} />}
    </div>
  )
}
