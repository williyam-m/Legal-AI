import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  CalendarPlus, ChevronLeft, ChevronRight, Copy, ExternalLink, Gavel, Link2, MapPin, Phone, RefreshCw, Users, Video,
} from 'lucide-react'
import { Empty, Field, Modal, Segmented, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import {
  addDays, dayKey, fmtDate, fmtDateTime, fmtDayLong, fmtTime, fromInputs, ist, istInstant, istToday, monthLabel,
  relativeDay, toInputs,
} from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const MODE_ICON = { call: Phone, video: Video, in_person: Users }
const KIND_LABEL = { hearing: 'Hearing', appointment: 'Appointment', meeting: 'Meeting', deadline: 'Deadline', reminder: 'Reminder', personal: 'Personal', busy: 'Busy' }

function EventModal({ ev, onClose, onChanged, isLawyer }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const cancel = async () => {
    setBusy(true)
    try { await api(`/calendar/events/${ev.id}/cancel`, { method: 'POST', body: {} }); toast('Cancelled'); onChanged(); onClose() } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  const Icon = MODE_ICON[ev.meeting_mode] || CalendarPlus
  const casePath = ev.case_id ? `${isLawyer ? '/lawyer' : '/client'}/cases/${ev.case_id}` : null
  return (
    <Modal title={ev.title} onClose={onClose} footer={(
      <>
        {casePath && <Link to={ev.hearing_id ? casePath + '?tab=hearings' : casePath} className="btn">Open case</Link>}
        {ev.cancellable && ev.status !== 'cancelled' && <button className="btn btn-danger" disabled={busy} onClick={cancel}>Cancel {ev.kind === 'appointment' ? 'appointment' : 'event'}</button>}
        <button className="btn btn-primary" onClick={onClose}>Done</button>
      </>
    )}>
      <div className="row wrap gap-4"><span className={`badge ${ev.kind === 'hearing' ? 'badge-solid' : ''}`}>{KIND_LABEL[ev.kind]}</span>
        {ev.status !== 'confirmed' && <span className="badge">{ev.status === 'tentative' ? 'Awaiting confirmation' : 'Cancelled'}</span>}
        {ev.synced_to_google && <span className="badge">On Google Calendar</span>}
      </div>
      <dl className="kv">
        <dt>When</dt><dd>{ev.all_day ? fmtDate(ev.starts_at) : `${fmtDateTime(ev.starts_at)} to ${fmtTime(ev.ends_at)}`}</dd>
        {ev.with_name && <><dt>With</dt><dd>{ev.with_name}</dd></>}
        {ev.meeting_mode_label && <><dt>Type</dt><dd className="row gap-4"><Icon size={14} />{ev.meeting_mode_label}</dd></>}
        {ev.location && <><dt>Where</dt><dd className="row gap-4"><MapPin size={14} />{ev.location}</dd></>}
        {ev.case_title && <><dt>Case</dt><dd>{ev.case_title}</dd></>}
        {ev.description && <><dt>Details</dt><dd className="prewrap">{ev.description}</dd></>}
      </dl>
      {ev.kind === 'hearing' && !isLawyer && ev.status === 'confirmed' && ev.client_must_attend != null && (
        <div className="notice"><Gavel />{ev.client_must_attend ? 'Your lawyer has asked you to attend.' : 'Your lawyer has marked attendance as optional.'}</div>
      )}
    </Modal>
  )
}

function NewEventModal({ day, onClose, onCreated }) {
  const toast = useToast()
  const { data: clients } = useApi('/clients')
  const init = toInputs(day || new Date(Date.now() + 3600000))
  const [f, setF] = useState({ kind: 'meeting', title: '', date: init.date, time: '11:00', minutes: 60, client_id: '', meeting_mode: 'in_person', location: '', description: '' })
  const [busy, setBusy] = useState(false)
  const set = (p) => setF((x) => ({ ...x, ...p }))
  const save = async () => {
    setBusy(true)
    const starts = fromInputs(f.date, f.time)
    try {
      await api('/calendar/events', {
        method: 'POST',
        body: {
          kind: f.kind, title: f.title, starts_at: starts, ends_at: new Date(new Date(starts).getTime() + f.minutes * 60000).toISOString(),
          client_id: f.client_id || null, meeting_mode: ['appointment', 'meeting'].includes(f.kind) ? f.meeting_mode : null,
          location: f.location || null, description: f.description || null,
        },
      })
      toast('Added to your calendar'); onCreated(); onClose()
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }
  return (
    <Modal title="New event" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || f.title.trim().length < 2} onClick={save}>Save</button></>}>
      <Segmented value={f.kind} onChange={(kind) => set({ kind })} options={[{ value: 'meeting', label: 'Meeting' }, { value: 'appointment', label: 'Appointment' }, { value: 'deadline', label: 'Deadline' }, { value: 'busy', label: 'Busy' }]} />
      <Field label="Title"><input className="input" value={f.title} onChange={(e) => set({ title: e.target.value })} placeholder={f.kind === 'busy' ? 'Out of office' : 'Conference with client'} /></Field>
      <div className="grid-3">
        <Field label="Date"><input className="input" type="date" value={f.date} onChange={(e) => set({ date: e.target.value })} /></Field>
        <Field label="Time"><input className="input" type="time" value={f.time} onChange={(e) => set({ time: e.target.value })} /></Field>
        <Field label="Length"><select className="select" value={f.minutes} onChange={(e) => set({ minutes: Number(e.target.value) })}>{[15, 30, 45, 60, 90, 120, 180, 240].map((m) => <option key={m} value={m}>{m < 60 ? `${m} min` : `${m / 60} h`}</option>)}</select></Field>
      </div>
      {f.kind !== 'busy' && (
        <Field label="Client (optional)" hint="Shared events appear in the client's calendar, with reminders.">
          <select className="select" value={f.client_id} onChange={(e) => set({ client_id: e.target.value })}>
            <option value="">No client</option>
            {clients?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
      )}
      {['appointment', 'meeting'].includes(f.kind) && (
        <Field label="How"><Segmented value={f.meeting_mode} onChange={(meeting_mode) => set({ meeting_mode })} options={[{ value: 'in_person', label: 'In person' }, { value: 'call', label: 'Phone' }, { value: 'video', label: 'Video' }]} /></Field>
      )}
      <Field label="Location (optional)"><input className="input" value={f.location} onChange={(e) => set({ location: e.target.value })} /></Field>
    </Modal>
  )
}

function Integrations() {
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const { data, reload } = useApi('/calendar/integrations')
  useEffect(() => {
    const g = params.get('google')
    if (g) {
      toast(g === 'connected' ? 'Google Calendar connected' : g === 'cancelled' ? 'Google connection cancelled' : "Couldn't connect Google Calendar", { error: g !== 'connected' })
      params.delete('google'); setParams(params, { replace: true }); reload()
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null
  const g = data.google
  const connect = async () => { try { const { url } = await api('/calendar/google/connect', { method: 'POST' }); window.location.href = url } catch (e) { toast(e.message, { error: true }) } }
  return (
    <div className="card mt-24">
      <div className="card-head"><h3>Sync with other calendars</h3></div>
      <div className="card-body col gap-16">
        <div className="row-top between wrap gap-12">
          <div className="grow"><b>Google Calendar</b>
            <p className="small muted mt-4">{g.connected ? `Connected as ${g.email}. Hearings and appointments are copied to Google, and your Google events block busy times.` : 'Copy hearings and appointments to Google Calendar and keep your free time accurate.'}</p>
            {g.error && <p className="small mt-4">{g.error}</p>}
          </div>
          {g.connected ? (
            <div className="row">
              <button className="btn btn-sm" onClick={async () => { await api('/calendar/google/sync', { method: 'POST' }); toast('Syncing now') }}><RefreshCw />Sync now</button>
              <button className="btn btn-sm btn-ghost" onClick={async () => { await api('/calendar/google', { method: 'DELETE' }); reload() }}>Disconnect</button>
            </div>
          ) : g.available ? <button className="btn btn-sm btn-primary" onClick={connect}><ExternalLink />Connect Google</button>
            : <span className="badge">Not set up on this server</span>}
        </div>
        <div className="row-top between wrap gap-12" style={{ paddingTop: 16, borderTop: '1px solid var(--line)' }}>
          <div className="grow"><b>Other calendar apps</b><p className="small muted mt-4">Copy your private calendar link and add it to Apple or Outlook calendar (“Add calendar from URL”). Keep it secret.</p></div>
          <div className="row wrap">
            <button className="btn btn-sm" onClick={async () => {
              try { await navigator.clipboard.writeText(data.feed_url); toast('Link copied') } catch { toast("Couldn't copy the link. Check your browser permissions.", { error: true }) }
            }}><Copy />Copy link</button>
            <button className="btn btn-sm btn-ghost" onClick={async () => { await api('/calendar/feed/rotate', { method: 'POST' }); reload(); toast('New link created. The old one no longer works.') }}><Link2 />New link</button>
          </div>
        </div>
      </div>
    </div>
  )
}

export default function CalendarPage() {
  const { isLawyer } = useAuth()
  const [view, setView] = useState('month')
  const [cursor, setCursor] = useState(() => { const t = ist(new Date()); return { y: t.y, m: t.m } })
  const [selected, setSelected] = useState(null)
  const [creating, setCreating] = useState(null)
  const range = useMemo(() => {
    if (view === 'agenda') { const s = istToday(); return { start: addDays(s, -1), end: addDays(s, 60) } }
    const first = istInstant(cursor.y, cursor.m, 1)
    const offset = (ist(first).wd + 6) % 7
    const start = addDays(first, -offset)
    return { start, end: addDays(start, 42) }
  }, [view, cursor])
  const { data, reload } = useApi('/calendar/events', { query: { start: range.start.toISOString(), end: range.end.toISOString() } })
  useEvent('calendar.updated', () => reload())
  const events = data || []
  const byDay = useMemo(() => {
    const map = {}
    for (const e of events) (map[dayKey(e.starts_at)] ||= []).push(e)
    return map
  }, [events])

  const upcoming = events.filter((e) => new Date(e.ends_at) >= new Date())
  const agendaDays = Object.entries(upcoming.reduce((acc, e) => { (acc[dayKey(e.starts_at)] ||= []).push(e); return acc }, {}))

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>{isLawyer ? 'Calendar' : 'Appointments'}</h1><p>{isLawyer ? 'Hearings, appointments and meetings in Indian Standard Time.' : 'Your hearings and meetings with your lawyers.'}</p></div>
        <div className="row">
          <Segmented value={view} onChange={setView} options={[{ value: 'month', label: 'Month' }, { value: 'agenda', label: 'Agenda' }]} />
          {isLawyer && <button className="btn btn-primary" onClick={() => setCreating(new Date())}><CalendarPlus />New event</button>}
          {!isLawyer && <Link to="/client/lawyers" className="btn btn-primary"><CalendarPlus />Book a meeting</Link>}
        </div>
      </div>

      {view === 'month' ? (
        <>
          <div className="row between mb-16">
            <h3 style={{ fontSize: 18 }}>{monthLabel(istInstant(cursor.y, cursor.m, 1))}</h3>
            <div className="row">
              <button className="btn btn-icon btn-sm" aria-label="Previous month" onClick={() => setCursor((c) => (c.m === 0 ? { y: c.y - 1, m: 11 } : { y: c.y, m: c.m - 1 }))}><ChevronLeft /></button>
              <button className="btn btn-sm" onClick={() => { const t = ist(new Date()); setCursor({ y: t.y, m: t.m }) }}>Today</button>
              <button className="btn btn-icon btn-sm" aria-label="Next month" onClick={() => setCursor((c) => (c.m === 11 ? { y: c.y + 1, m: 0 } : { y: c.y, m: c.m + 1 }))}><ChevronRight /></button>
            </div>
          </div>
          <div className="cal-grid">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <div key={d} className="dow">{d}</div>)}
            {Array.from({ length: 42 }, (_, i) => {
              const day = addDays(range.start, i)
              const t = ist(day)
              const list = byDay[dayKey(day)] || []
              return (
                <div key={i} className={`cal-cell ${t.m !== cursor.m ? 'other' : ''} ${dayKey(day) === dayKey(new Date()) ? 'today' : ''}`}
                  onClick={() => isLawyer && setCreating(istInstant(t.y, t.m, t.d, 11))}>
                  <span className="d">{t.d}</span>
                  {list.slice(0, 3).map((e) => (
                    <div key={e.id} className={`ev ${e.kind} ${e.status}`} title={e.title} onClick={(ev) => { ev.stopPropagation(); setSelected(e) }}>
                      {!e.all_day && `${fmtTime(e.starts_at).replace(':00', '')} `}{e.title}
                    </div>
                  ))}
                  {list.length > 3 && <span className="tiny muted">+{list.length - 3} more</span>}
                  {list.length > 0 && <div className="ev-dots">{list.slice(0, 4).map((e) => <i key={e.id} />)}</div>}
                </div>
              )
            })}
          </div>
        </>
      ) : agendaDays.length === 0 ? (
        <div className="card"><Empty icon={CalendarPlus} title="Nothing scheduled">{isLawyer ? 'Hearings you add to cases and appointments booked by clients appear here.' : 'Hearings and appointments will appear here.'}</Empty></div>
      ) : (
        <div>
          {agendaDays.map(([k, list]) => (
            <div key={k} className="agenda-day">
              <div><b>{relativeDay(list[0].starts_at)}</b><div className="small muted">{fmtDayLong(list[0].starts_at)}</div></div>
              <div className="col">
                {list.map((e) => {
                  const Icon = e.kind === 'hearing' ? Gavel : MODE_ICON[e.meeting_mode] || CalendarPlus
                  return (
                    <div key={e.id} className={`agenda-ev ${e.kind}`} onClick={() => setSelected(e)} role="button" tabIndex={0} onKeyDown={(x) => { if (x.key === 'Enter') setSelected(e) }}>
                      <span className="bar" />
                      <div className="when small"><b>{e.all_day ? 'All day' : fmtTime(e.starts_at)}</b><div className="muted tiny">{!e.all_day && fmtTime(e.ends_at)}</div></div>
                      <div className="what">
                        <div className="title"><Icon size={14} /><b>{e.title}</b>{e.status === 'tentative' && <span className="badge">Awaiting confirmation</span>}</div>
                        <div className="small muted meta">{[e.with_name, e.location, e.case_title].filter(Boolean).join(' · ')}</div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      )}
      <Integrations />
      {selected && <EventModal ev={selected} isLawyer={isLawyer} onClose={() => setSelected(null)} onChanged={reload} />}
      {creating && <NewEventModal day={creating} onClose={() => setCreating(null)} onCreated={reload} />}
    </div>
  )
}
