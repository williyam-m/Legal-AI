import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bot, ExternalLink, FileText, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Video } from 'lucide-react'
import { useCalls } from '../../components/Calls'
import { DocumentList } from '../../components/Documents'
import { StateDistrictFields } from '../../components/LocationPicker'
import { Avatar, Empty, ErrorState, Field, Markdown, Modal, PageLoader, Segmented, Switch, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { duration, fmtDateTime } from '../../lib/format'
import { useApi, useCatalog } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

/* ---------------------------------------------------------------- calls */
export function CallsPage() {
  const { isLawyer } = useAuth()
  const calls = useCalls()
  const { data, error, loading, reload } = useApi('/calls')
  const [open, setOpen] = useState(null)
  useEvent('call.ended', () => reload())
  useEvent('call.summarized', () => reload())
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const label = (c) => {
    if (c.direction === 'assistant_outbound') return 'Reminder call by your assistant'
    if (c.handled_by === 'assistant') return 'Answered by your assistant'
    if (c.status === 'missed' || c.status === 'no_answer') return c.incoming ? 'Missed call' : 'No answer'
    if (c.status === 'declined') return 'Declined'
    const kind = c.media === 'video' ? 'video call' : 'call'
    return c.incoming ? `Incoming ${kind}` : `Outgoing ${kind}`
  }
  return (
    <div className="page">
      <div className="page-head"><div><h1>Calls</h1><p>Voice and video calls with your clients, with transcripts saved to the case file, including the ones your assistant handled.</p></div></div>
      {data.length === 0 ? <div className="card"><Empty icon={Phone} title="No calls yet">Call a client from their chat. If you miss a call, your assistant picks up.</Empty></div> : (
        <div className="card list">
          {data.map((c) => {
            const Icon = c.direction === 'assistant_outbound' ? PhoneOutgoing : c.handled_by === 'assistant' ? Bot : ['missed', 'no_answer', 'declined'].includes(c.status) ? PhoneMissed : c.media === 'video' ? Video : PhoneIncoming
            return (
              <div key={c.id} className="list-item clickable" onClick={() => setOpen(c)}>
                <Avatar name={c.other?.name} initials={c.other?.initials} size="sm" />
                <div className="grow"><b className="small">{c.other?.name}</b><div className="tiny muted row gap-4"><Icon size={12} />{label(c)} · {fmtDateTime(c.created_at)}</div>
                  {c.summary && <div className="small muted clamp-2 mt-4">{c.summary}</div>}</div>
                <span className="small muted">{c.duration_seconds ? duration(c.duration_seconds) : ''}</span>
                {c.conversation_id && <button className="btn btn-ghost btn-icon btn-sm" onClick={(e) => { e.stopPropagation(); calls.start(c.conversation_id) }} aria-label="Call back"><Phone /></button>}
              </div>
            )
          })}
        </div>
      )}
      {open && (
        <Modal title={`${label(open)} · ${open.other?.name}`} onClose={() => setOpen(null)} footer={<>{open.conversation_id && <Link className="btn" to={`/${isLawyer ? 'lawyer' : 'client'}/messages?c=${open.conversation_id}`}>Open chat</Link>}<button className="btn btn-primary" onClick={() => setOpen(null)}>Close</button></>}>
          <p className="small muted">{fmtDateTime(open.created_at)}{open.duration_seconds ? ` · ${duration(open.duration_seconds)}` : ''}</p>
          {open.summary && <div className="notice"><Bot /><div>{open.summary}</div></div>}
          {open.transcript?.length > 0 ? (
            <div className="col gap-8">
              {open.transcript.map((t, i) => (
                <div key={i} className={`bubble-row ${t.role === 'client' ? '' : 'mine'}`} style={{ maxWidth: '90%' }}>
                  <div className={`bubble ${t.role === 'assistant' ? 'assistant' : ''}`}><div className="bubble-who">{t.name || (t.role === 'client' ? open.other?.name : open.assistant_name || 'Assistant')}</div><Markdown text={t.text} compact /></div>
                </div>
              ))}
            </div>
          ) : <p className="muted small">{open.status === 'ended' && open.transcribe ? 'Nothing was transcribed on this call.' : 'No transcript for this call.'}</p>}
        </Modal>
      )}
    </div>
  )
}

/* ---------------------------------------------------------------- documents */
export function DocumentsPage() {
  const { isLawyer } = useAuth()
  const { data, error, loading, reload } = useApi('/documents')
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  return (
    <div className="page">
      <div className="page-head"><div><h1>Documents</h1><p>{isLawyer ? 'Every document across your clients and cases. Upload from a case or a client to keep things organised.' : 'Documents you and your lawyers have shared. Upload new ones from a case or a chat.'}</p></div></div>
      <div className="card">{data.length ? <DocumentList docs={data} onChanged={reload} /> : <Empty icon={FileText} title="No documents yet">Upload documents from a case page or share them in a chat.</Empty>}</div>
    </div>
  )
}

/* ---------------------------------------------------------------- profile & practice */
export function LawyerProfileSettings() {
  const toast = useToast()
  const catalog = useCatalog()
  const { refreshUser } = useAuth()
  const { data, error, loading, reload } = useApi('/lawyers/me/profile')
  const { data: practice, reload: reloadPractice } = useApi('/practice')
  const [f, setF] = useState(null)
  const [p, setP] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (data) setF({
      headline: data.headline || '', bio: data.bio || '', practice_areas: data.practice_area_keys, languages: data.language_codes,
      courts: data.courts.join('\n'), state: data.state, district: data.district, city: data.city || '', office_address: data.office_address || '',
      consultation_fee: data.consultation_fee ?? '', fee_note: data.fee_note || '', bar_council: data.bar_council || '',
      enrolment_number: data.enrolment_number || '', enrolment_year: data.enrolment_year || '', accepting_clients: data.accepting_clients, availability: data.availability,
    })
  }, [data])
  useEffect(() => { if (practice) setP({ name: practice.name, address: practice.address || '', phone: practice.phone || '', email: practice.email || '' }) }, [practice])
  if (loading || !f) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const set = (patch) => setF((x) => ({ ...x, ...patch }))
  const toggle = (k, v) => set({ [k]: f[k].includes(v) ? f[k].filter((x) => x !== v) : [...f[k], v] })
  const save = async () => {
    setBusy(true)
    try {
      await api('/lawyers/me/profile', { method: 'PATCH', body: { ...f, courts: f.courts.split('\n').map((s) => s.trim()).filter(Boolean), consultation_fee: f.consultation_fee === '' ? null : Number(f.consultation_fee), enrolment_year: f.enrolment_year ? Number(f.enrolment_year) : null, city: f.city || null, office_address: f.office_address || null, fee_note: f.fee_note || null } })
      if (practice?.members?.find((m) => m.role === 'owner')) await api('/practice', { method: 'PATCH', body: p }).catch(() => {})
      toast('Profile saved'); reload(); reloadPractice(); refreshUser()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <div className="page" style={{ maxWidth: 920 }}>
      <div className="page-head">
        <div><h1>Profile & practice</h1><p>This is what clients see in the directory.</p></div>
        <div className="row"><Link to={`/lawyers/${data.slug}`} target="_blank" className="btn"><ExternalLink />View public profile</Link><button className="btn btn-primary" onClick={save} disabled={busy}>{busy && <span className="spinner" />}Save</button></div>
      </div>
      <div className="col gap-16">
        <div className="card card-pad col gap-12">
          <div className="row between"><div><b>Taking new clients</b><div className="small muted">Turn off to hide the request button on your profile.</div></div><Switch checked={f.accepting_clients} onChange={(v) => set({ accepting_clients: v })} label="Accepting clients" /></div>
          <div className="row between"><div><b>Status</b><div className="small muted">When you're busy or away, your assistant covers for you.</div></div>
            <Segmented value={f.availability} onChange={(v) => set({ availability: v })} options={[{ value: 'available', label: 'Available' }, { value: 'busy', label: 'In court' }, { value: 'away', label: 'Away' }]} /></div>
        </div>
        <div className="card card-pad col gap-12">
          <Field label="Headline"><input className="input" maxLength={160} value={f.headline} onChange={(e) => set({ headline: e.target.value })} /></Field>
          <Field label="About you"><textarea className="textarea" rows={5} maxLength={4000} value={f.bio} onChange={(e) => set({ bio: e.target.value })} /></Field>
          <Field label="Areas of practice"><div className="chips">{catalog?.practice_areas.map((a) => <button key={a.key} type="button" className={`chip ${f.practice_areas.includes(a.key) ? 'on' : ''}`} onClick={() => toggle('practice_areas', a.key)}>{a.label}</button>)}</div></Field>
          <Field label="Languages"><div className="chips">{catalog?.languages.map((l) => <button key={l.code} type="button" className={`chip ${f.languages.includes(l.code) ? 'on' : ''}`} onClick={() => toggle('languages', l.code)}>{l.label}</button>)}</div></Field>
          <Field label="Courts you appear in" hint="One per line"><textarea className="textarea" rows={3} value={f.courts} onChange={(e) => set({ courts: e.target.value })} /></Field>
        </div>
        <div className="card card-pad col gap-12">
          <StateDistrictFields state={f.state} district={f.district} required onChange={(v) => set(v)} />
          <div className="grid-2">
            <Field label="City"><input className="input" value={f.city} onChange={(e) => set({ city: e.target.value })} /></Field>
            <Field label="Consultation fee (₹)"><input className="input" type="number" min="0" value={f.consultation_fee} onChange={(e) => set({ consultation_fee: e.target.value })} /></Field>
          </div>
          <Field label="Fee note"><input className="input" maxLength={200} value={f.fee_note} onChange={(e) => set({ fee_note: e.target.value })} /></Field>
          <Field label="Office address" hint="Shared with clients who book an in-person meeting."><textarea className="textarea" rows={2} value={f.office_address} onChange={(e) => set({ office_address: e.target.value })} /></Field>
          <div className="grid-3">
            <Field label="Bar Council"><input className="input" value={f.bar_council} onChange={(e) => set({ bar_council: e.target.value })} /></Field>
            <Field label="Enrolment no."><input className="input" value={f.enrolment_number} onChange={(e) => set({ enrolment_number: e.target.value })} /></Field>
            <Field label="Year"><input className="input" type="number" value={f.enrolment_year} onChange={(e) => set({ enrolment_year: e.target.value })} /></Field>
          </div>
        </div>
        {p && (
          <div className="card card-pad col gap-12">
            <h3>Practice</h3>
            <div className="grid-2">
              <Field label="Practice / firm name"><input className="input" value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></Field>
              <Field label="Office phone"><input className="input" value={p.phone} onChange={(e) => setP({ ...p, phone: e.target.value })} /></Field>
            </div>
            <Field label="Members"><div className="col gap-8">{practice.members.map((m) => <div key={m.id} className="row gap-12"><Avatar name={m.name} initials={m.initials} size="sm" /><span className="grow">{m.name}</span><span className="badge">{m.role}</span></div>)}</div></Field>
          </div>
        )}
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- client account settings */
export function AccountSettings() {
  const toast = useToast()
  const catalog = useCatalog()
  const { user, setUser } = useAuth()
  const [f, setF] = useState({ full_name: user.full_name, phone: user.phone || '', preferred_language: user.preferred_language, state: user.state || 'Tamil Nadu', district: user.district || 'Chennai' })
  const [pw, setPw] = useState({ current_password: '', new_password: '' })
  const save = async () => {
    try { setUser(await api('/auth/me', { method: 'PATCH', body: { ...f, phone: f.phone || null } })); toast('Saved') } catch (e) { toast(e.message, { error: true }) }
  }
  const changePw = async () => {
    try { await api('/auth/change-password', { method: 'POST', body: pw }); setPw({ current_password: '', new_password: '' }); toast('Password changed') } catch (e) { toast(e.message, { error: true }) }
  }
  return (
    <div className="page" style={{ maxWidth: 720 }}>
      <div className="page-head"><div><h1>Settings</h1><p>Your details and preferences.</p></div></div>
      <div className="card card-pad col gap-12">
        <Field label="Full name"><input className="input" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <div className="grid-2">
          <Field label="Email"><input className="input" value={user.email} disabled /></Field>
          <Field label="Mobile"><input className="input" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></Field>
        </div>
        <Field label="Preferred language" hint="Your lawyer's assistant replies and reads aloud in this language."><select className="select" value={f.preferred_language} onChange={(e) => setF({ ...f, preferred_language: e.target.value })}>{catalog?.languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}</select></Field>
        <StateDistrictFields state={f.state} district={f.district} required onChange={(v) => setF({ ...f, ...v })} />
        <div><button className="btn btn-primary" onClick={save}>Save</button></div>
      </div>
      <div className="card card-pad col gap-12 mt-16">
        <h3>Change password</h3>
        <div className="grid-2">
          <Field label="Current password"><input className="input" type="password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="New password"><input className="input" type="password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
        </div>
        <div><button className="btn" disabled={!pw.current_password || pw.new_password.length < 8} onClick={changePw}>Change password</button></div>
      </div>
    </div>
  )
}
