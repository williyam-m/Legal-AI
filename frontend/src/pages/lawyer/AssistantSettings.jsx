import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Bell, Bot, CalendarClock, MessageSquare, Phone, PhoneOutgoing, Play, Send, ShieldAlert, Sparkles, X } from 'lucide-react'
import { Empty, ErrorState, Field, Markdown, Modal, PageLoader, Segmented, Switch, Tabs, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { fmtDateTime, fromInputs, timeAgo } from '../../lib/format'
import { useApi, useCatalog } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const CAPS = [
  ['share_case_updates', 'Share case updates', 'Tell clients the current stage of their case and the latest brief.'],
  ['share_hearing_dates', 'Share hearing dates', 'Tell clients their next hearing, court and hall.'],
  ['schedule_appointments', 'Book appointments', 'Offer free slots from your calendar and book them.'],
  ['answer_legal_questions', 'Answer general legal questions', 'Using the built-in guides on Indian law (never advice on their case).'],
  ['take_messages', 'Take messages', 'Note what the client wants and add it to your tasks.'],
  ['request_documents', 'Remind about documents', 'Tell clients which documents you are waiting for.'],
]
const REMINDERS = [
  ['hearing_reminders', 'Hearing reminders', 'Before every scheduled hearing'],
  ['appointment_reminders', 'Appointment reminders', 'Before meetings booked with you'],
  ['deadline_reminders', 'Deadline reminders', 'Before tasks you assign to a client are due'],
  ['document_requests', 'Document requests', 'When you ask a client for a document'],
  ['case_updates', 'Case updates', 'When you move a case to a new stage'],
]
const OFFSETS = [[1, '1 h'], [3, '3 h'], [24, '1 day'], [48, '2 days'], [72, '3 days'], [168, '1 week']]

function Row({ title, desc, children }) {
  return <div className="setting"><div className="txt"><b>{title}</b>{desc && <span>{desc}</span>}</div><div className="row">{children}</div></div>
}

function Preview({ name }) {
  const { data: clients } = useApi('/clients')
  const [clientId, setClientId] = useState('')
  const [channel, setChannel] = useState('chat')
  const [text, setText] = useState('')
  const [log, setLog] = useState([])
  const [busy, setBusy] = useState(false)
  const send = async (msg) => {
    const m = (msg || text).trim()
    if (!m) return
    setText(''); setBusy(true)
    setLog((l) => [...l, { me: true, text: m }])
    try {
      const r = await api('/assistant/preview', { method: 'POST', body: { message: m, client_id: clientId || null, channel } })
      setLog((l) => [...l, { me: false, text: r.reply, as: r.as_client }])
    } catch (e) { setLog((l) => [...l, { me: false, text: e.message }]) } finally { setBusy(false) }
  }
  return (
    <div className="card">
      <div className="card-head"><div className="row"><Play size={16} /><h3>Try it out</h3></div><span className="tiny muted">Nothing is booked or sent</span></div>
      <div className="card-body col gap-12">
        <div className="row wrap">
          <select className="select" style={{ flex: 1, minWidth: 160 }} value={clientId} onChange={(e) => setClientId(e.target.value)}>
            <option value="">As a sample client</option>
            {clients?.map((c) => <option key={c.id} value={c.id}>As {c.name}</option>)}
          </select>
          <Segmented value={channel} onChange={setChannel} options={[{ value: 'chat', label: 'Chat' }, { value: 'call', label: 'Call' }]} />
        </div>
        <div className="col gap-8" style={{ minHeight: 160, maxHeight: 360, overflowY: 'auto', padding: 4 }}>
          {log.length === 0 && (
            <div className="ai-suggest">
              {['When is my next hearing?', 'Can I meet tomorrow evening?', 'What documents do you need from me?', 'The police came to my house today!', 'What is anticipatory bail?'].map((s) => <button key={s} onClick={() => send(s)}>{s}</button>)}
            </div>
          )}
          {log.map((m, i) => (
            <div key={i} className={`bubble-row ${m.me ? 'mine' : ''}`} style={{ maxWidth: '92%' }}>
              <div className={`bubble ${m.me ? '' : 'assistant'}`}>{!m.me && <div className="bubble-who"><Bot />{name}</div>}{m.me ? m.text : <Markdown text={m.text} compact />}</div>
            </div>
          ))}
          {busy && <div className="typing"><span /><span /><span /></div>}
        </div>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); send() }}>
          <textarea rows={1} value={text} placeholder="Write as a client would…" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} />
          <button className="btn btn-primary btn-icon btn-sm" disabled={!text.trim() || busy} aria-label="Send"><Send /></button>
        </form>
      </div>
    </div>
  )
}

function Activity() {
  const { data, error, loading, reload } = useApi('/assistant/activity', { query: { limit: 100 } })
  useEvent('assistant.action', () => reload())
  if (loading) return <PageLoader />
  if (error) return <ErrorState error={error} onRetry={reload} />
  if (!data.length) return <div className="card"><Empty icon={Bot} title="Nothing yet">Everything your assistant does for you is listed here.</Empty></div>
  const ICON = { chat: MessageSquare, call: Phone, outbound: PhoneOutgoing }
  return (
    <div className="card list">
      {data.map((a) => {
        const I = ICON[a.channel] || Bot
        return (
          <div key={a.id} className="list-item" style={{ alignItems: 'flex-start' }}>
            <I size={16} style={{ marginTop: 3 }} />
            <div className="grow"><b className="small">{a.label}</b>{a.client_name && <span className="small muted"> · {a.client_name}</span>}<div className="small muted">{a.summary}</div></div>
            <span className="tiny subtle nowrap">{timeAgo(a.created_at)}</span>
          </div>
        )
      })}
    </div>
  )
}

function Outreach() {
  const toast = useToast()
  const [scope, setScope] = useState('upcoming')
  const { data, reload } = useApi('/assistant/outreach', { query: { scope } })
  const { data: clients } = useApi('/clients')
  const [creating, setCreating] = useState(false)
  const [f, setF] = useState({ client_id: '', channel: 'message', message: '', date: '', time: '10:00' })
  useEvent('outreach.updated', () => reload())
  const act = async (o, what) => {
    try { await api(`/assistant/outreach/${o.id}/${what}`, { method: 'POST' }); toast(what === 'cancel' ? 'Cancelled' : 'On its way'); reload() } catch (e) { toast(e.message, { error: true }) }
  }
  const create = async () => {
    try {
      await api('/assistant/outreach', { method: 'POST', body: { client_id: f.client_id, channel: f.channel, message: f.message, scheduled_for: f.date ? fromInputs(f.date, f.time) : null } })
      toast(f.date ? 'Scheduled' : 'Sending now'); setCreating(false); setF({ client_id: '', channel: 'message', message: '', date: '', time: '10:00' }); reload()
    } catch (e) { toast(e.message, { error: true }) }
  }
  const STATUS = { scheduled: 'Scheduled', in_progress: 'Calling…', completed: 'Done', no_answer: 'No answer', failed: 'Failed', cancelled: 'Cancelled', skipped: 'Not needed' }
  return (
    <div className="col gap-12">
      <div className="row between">
        <Segmented value={scope} onChange={setScope} options={[{ value: 'upcoming', label: 'Upcoming' }, { value: 'past', label: 'Sent' }]} />
        <button className="btn btn-primary btn-sm" onClick={() => setCreating(true)}><Bell />New reminder</button>
      </div>
      {!data ? <PageLoader /> : data.length === 0 ? <div className="card"><Empty icon={CalendarClock} title={scope === 'upcoming' ? 'No reminders scheduled' : 'Nothing sent yet'}>Reminders are planned automatically when you add hearings, appointments and document requests.</Empty></div> : (
        <div className="card list">
          {data.map((o) => (
            <div key={o.id} className="list-item" style={{ alignItems: 'flex-start' }}>
              {o.channel === 'call' ? <PhoneOutgoing size={16} style={{ marginTop: 3 }} /> : <MessageSquare size={16} style={{ marginTop: 3 }} />}
              <div className="grow">
                <div className="row wrap gap-4"><b className="small">{o.kind_label}</b><span className="small muted">· {o.client_name}{o.case_title ? ` · ${o.case_title}` : ''}</span></div>
                <div className="small muted clamp-2">{o.message}</div>
                <div className="tiny subtle mt-4">{scope === 'upcoming' ? fmtDateTime(o.scheduled_for) : `${STATUS[o.status]} · ${fmtDateTime(o.completed_at || o.scheduled_for)}`}{o.result?.fallback ? ' · sent as a message after no answer' : ''}{o.result?.confirmed === true ? ' · client confirmed' : o.result?.confirmed === false ? " · client can't make it" : ''}</div>
              </div>
              {o.status === 'scheduled' && <div className="row"><button className="btn btn-sm" onClick={() => act(o, 'send-now')}>Send now</button><button className="btn btn-ghost btn-icon btn-sm" aria-label="Cancel" onClick={() => act(o, 'cancel')}><X /></button></div>}
              {o.status !== 'scheduled' && <span className="badge">{STATUS[o.status]}</span>}
            </div>
          ))}
        </div>
      )}
      {creating && (
        <Modal title="New reminder or update" onClose={() => setCreating(false)} footer={<><button className="btn" onClick={() => setCreating(false)}>Cancel</button><button className="btn btn-primary" disabled={!f.client_id || f.message.trim().length < 3} onClick={create}>{f.date ? 'Schedule' : 'Send now'}</button></>}>
          <Field label="Client"><select className="select" value={f.client_id} onChange={(e) => setF({ ...f, client_id: e.target.value })}><option value="">Choose a client</option>{clients?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
          <Field label="How"><Segmented value={f.channel} onChange={(channel) => setF({ ...f, channel })} options={[{ value: 'message', label: 'Message' }, { value: 'call', label: 'Phone call' }]} /></Field>
          <Field label="What should the assistant say?"><textarea className="textarea" rows={4} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} placeholder="e.g. Please bring the original sale deed to the office on Friday." /></Field>
          <div className="grid-2">
            <Field label="Date (empty = now)"><input className="input" type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Field>
            <Field label="Time"><input className="input" type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} disabled={!f.date} /></Field>
          </div>
        </Modal>
      )}
    </div>
  )
}

export default function AssistantSettings() {
  const toast = useToast()
  const catalog = useCatalog()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'settings'
  const { data, error, loading, reload } = useApi('/assistant/settings')
  const [cfg, setCfg] = useState(null)
  const [saving, setSaving] = useState(false)
  useEffect(() => { if (data) setCfg(structuredClone(data.config)) }, [data])
  const dirty = useMemo(() => data && cfg && JSON.stringify(cfg) !== JSON.stringify(data.config), [cfg, data])
  const set = (path, value) => setCfg((c) => {
    const next = structuredClone(c)
    const keys = path.split('.')
    let o = next
    for (const k of keys.slice(0, -1)) o = o[k]
    o[keys.at(-1)] = value
    return next
  })
  const save = async () => {
    setSaving(true)
    try { await api('/assistant/settings', { method: 'PUT', body: cfg }); toast('Assistant updated'); await reload() } catch (e) { toast(e.message, { error: true }) } finally { setSaving(false) }
  }
  if (loading || (!cfg && !error)) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const st = data.status

  return (
    <div className="page">
      {params.get('welcome') && (
        <div className="notice strong mb-16"><Sparkles /><div className="grow"><b>Welcome to Legal AI!</b> Meet your assistant. It covers for you when you're in court or away. Review what it may do, then save.</div>
          <button className="btn btn-ghost btn-icon btn-sm" onClick={() => { params.delete('welcome'); setParams(params) }} aria-label="Dismiss"><X /></button></div>
      )}
      <div className="page-head">
        <div><h1>My assistant</h1><p>Answers your clients' chats and calls when you can't, and keeps them reminded - your way.</p></div>
        <div className="row"><span className={`dot ${st.answering_chats_now ? 'on' : ''}`} /><span className="small">{st.answering_chats_now ? 'Covering for you right now' : 'On standby - you are available'}</span></div>
      </div>
      <Tabs value={tab} onChange={(t) => setParams({ tab: t })} tabs={[{ value: 'settings', label: 'Settings' }, { value: 'reminders', label: 'Reminders & calls' }, { value: 'activity', label: 'Activity' }]} />
      <div className="mt-24">
        {tab === 'activity' && <Activity />}
        {tab === 'reminders' && <Outreach />}
        {tab === 'settings' && (
          <div className="grid-2" style={{ gridTemplateColumns: 'minmax(0, 1.5fr) minmax(320px, 1fr)', alignItems: 'start' }}>
            <div className="col gap-16">
              <div className="card card-pad">
                <Row title="Assistant is on" desc="Turn off to stop all automatic replies, calls and reminders."><Switch checked={cfg.enabled} onChange={(v) => set('enabled', v)} label="Assistant on" /></Row>
                <div className="grid-2 mt-8">
                  <Field label="Name"><input className="input" value={cfg.persona.name} maxLength={40} onChange={(e) => set('persona.name', e.target.value)} /></Field>
                  <Field label="Tone"><Segmented value={cfg.persona.tone} onChange={(v) => set('persona.tone', v)} options={[{ value: 'warm', label: 'Warm' }, { value: 'formal', label: 'Formal' }, { value: 'concise', label: 'Brief' }]} /></Field>
                </div>
                <Field label="Languages it may reply in">
                  <div className="chips mt-4">{catalog?.languages.slice(0, 9).map((l) => {
                    const on = cfg.persona.languages.includes(l.code)
                    return <button key={l.code} type="button" className={`chip ${on ? 'on' : ''}`} onClick={() => set('persona.languages', on ? cfg.persona.languages.filter((x) => x !== l.code) : [...cfg.persona.languages, l.code])}>{l.label}</button>
                  })}</div>
                </Field>
                <div className="mt-12"><Field label="Greeting (optional)" hint="Use {client}, {lawyer} and {assistant} as placeholders."><input className="input" value={cfg.persona.greeting} maxLength={300} placeholder="Vanakkam {client}! This is {assistant} from {lawyer}'s office." onChange={(e) => set('persona.greeting', e.target.value)} /></Field></div>
                <div className="mt-12"><Field label="Extra instructions (optional)" hint="e.g. Never discuss fees on chat. Always ask for the case number."><textarea className="textarea" rows={3} maxLength={1500} value={cfg.persona.custom_instructions} onChange={(e) => set('persona.custom_instructions', e.target.value)} /></Field></div>
              </div>

              <div className="card card-pad">
                <h3 className="mb-8 row"><MessageSquare size={16} />Chats</h3>
                <Row title="Reply to client messages" desc="Clients see replies marked with your assistant's name."><Switch checked={cfg.inbound_chat.enabled} onChange={(v) => set('inbound_chat.enabled', v)} label="Reply to chats" /></Row>
                <Row title="When">
                  <select className="select" value={cfg.inbound_chat.mode} onChange={(e) => set('inbound_chat.mode', e.target.value)}>
                    <option value="when_away">When I'm offline, busy or away</option><option value="outside_hours">Also outside office hours</option><option value="always">Always reply first</option>
                  </select>
                </Row>
                <h3 className="mb-8 mt-16 row"><Phone size={16} />Calls</h3>
                <Row title="Answer client calls" desc="If you're away, it picks up straight away."><Switch checked={cfg.inbound_calls.enabled} onChange={(v) => set('inbound_calls.enabled', v)} label="Answer calls" /></Row>
                <Row title="Pick up after" desc="Seconds of ringing before the assistant takes a call you don't answer.">
                  <select className="select" style={{ width: 120 }} value={cfg.inbound_calls.ring_seconds} onChange={(e) => set('inbound_calls.ring_seconds', Number(e.target.value))}>{[10, 15, 20, 25, 30, 45, 60].map((s) => <option key={s} value={s}>{s} sec</option>)}</select>
                </Row>
                <Row title="Answer every call first"><Switch checked={cfg.inbound_calls.mode === 'always'} onChange={(v) => set('inbound_calls.mode', v ? 'always' : 'when_away')} label="Always answer" /></Row>
                <Row title="Transcribe calls with clients" desc="Voice and video calls are written out live, summarised, and saved to the case file and memory. Both sides see that the call is being transcribed."><Switch checked={cfg.call_transcripts?.enabled ?? true} onChange={(v) => set('call_transcripts.enabled', v)} label="Transcribe calls" /></Row>
              </div>

              <div className="card card-pad">
                <h3 className="mb-8 row"><Bot size={16} />What it may do</h3>
                {CAPS.map(([k, t, d]) => <Row key={k} title={t} desc={d}><Switch checked={cfg.capabilities[k]} onChange={(v) => set(`capabilities.${k}`, v)} label={t} /></Row>)}
              </div>

              <div className="card card-pad" id="hours">
                <h3 className="mb-8 row"><CalendarClock size={16} />Office hours & appointments</h3>
                <Field label="Working days"><div className="chips">{DAYS.map((d, i) => {
                  const on = cfg.office_hours.days.includes(i)
                  return <button key={d} type="button" className={`chip ${on ? 'on' : ''}`} onClick={() => set('office_hours.days', on ? cfg.office_hours.days.filter((x) => x !== i) : [...cfg.office_hours.days, i].sort())}>{d}</button>
                })}</div></Field>
                <div className="grid-2 mt-12">
                  <Field label="From"><input className="input" type="time" value={cfg.office_hours.start} onChange={(e) => set('office_hours.start', e.target.value)} /></Field>
                  <Field label="To"><input className="input" type="time" value={cfg.office_hours.end} onChange={(e) => set('office_hours.end', e.target.value)} /></Field>
                  <Field label="Appointment length"><select className="select" value={cfg.appointments.duration_minutes} onChange={(e) => set('appointments.duration_minutes', Number(e.target.value))}>{[15, 20, 30, 45, 60, 90].map((m) => <option key={m} value={m}>{m} min</option>)}</select></Field>
                  <Field label="Gap between meetings"><select className="select" value={cfg.appointments.buffer_minutes} onChange={(e) => set('appointments.buffer_minutes', Number(e.target.value))}>{[0, 5, 10, 15, 30].map((m) => <option key={m} value={m}>{m} min</option>)}</select></Field>
                  <Field label="Minimum notice"><select className="select" value={cfg.appointments.min_notice_hours} onChange={(e) => set('appointments.min_notice_hours', Number(e.target.value))}>{[0, 1, 2, 3, 6, 12, 24, 48].map((m) => <option key={m} value={m}>{m} h</option>)}</select></Field>
                  <Field label="Book up to"><select className="select" value={cfg.appointments.max_days_ahead} onChange={(e) => set('appointments.max_days_ahead', Number(e.target.value))}>{[7, 14, 21, 30, 60].map((m) => <option key={m} value={m}>{m} days ahead</option>)}</select></Field>
                </div>
                <Field label="Meeting types offered"><div className="chips mt-4">{[['call', 'Phone call'], ['video', 'Video call'], ['in_person', 'In person']].map(([v, l]) => {
                  const on = cfg.appointments.modes.includes(v)
                  return <button key={v} type="button" className={`chip ${on ? 'on' : ''}`} onClick={() => set('appointments.modes', on ? cfg.appointments.modes.filter((x) => x !== v) : [...cfg.appointments.modes, v])}>{l}</button>
                })}</div></Field>
                <Row title="Confirm bookings automatically" desc="Off: bookings wait for your confirmation."><Switch checked={cfg.appointments.auto_confirm} onChange={(v) => set('appointments.auto_confirm', v)} label="Auto confirm" /></Row>
              </div>

              <div className="card card-pad">
                <h3 className="mb-8 row"><PhoneOutgoing size={16} />Reminders to clients</h3>
                <Row title="Send reminders and updates" desc="By message, or by a short automated phone call in the app."><Switch checked={cfg.outbound.enabled} onChange={(v) => set('outbound.enabled', v)} label="Reminders" /></Row>
                {REMINDERS.map(([k, t, d]) => {
                  const r = cfg.outbound[k]
                  const instant = k === 'document_requests' || k === 'case_updates'
                  return (
                    <div key={k} className="setting" style={{ flexDirection: 'column', alignItems: 'stretch', gap: 10 }}>
                      <div className="row between"><div className="txt"><b>{t}</b><span>{d}</span></div><Switch checked={r.enabled} onChange={(v) => set(`outbound.${k}.enabled`, v)} label={t} /></div>
                      {r.enabled && (
                        <div className="row wrap gap-12">
                          <Segmented value={r.channel} onChange={(v) => set(`outbound.${k}.channel`, v)} options={[{ value: 'message', label: 'Message' }, { value: 'call', label: 'Call' }]} />
                          {!instant && <div className="chips">{OFFSETS.map(([h, l]) => {
                            const on = r.offsets_hours.includes(h)
                            return <button key={h} type="button" className={`chip ${on ? 'on' : ''}`} onClick={() => set(`outbound.${k}.offsets_hours`, on ? r.offsets_hours.filter((x) => x !== h) : [...r.offsets_hours, h].sort((a, b) => b - a))}>{l} before</button>
                          })}</div>}
                        </div>
                      )}
                    </div>
                  )
                })}
                <div className="grid-3 mt-12">
                  <Field label="Quiet from"><input className="input" type="time" value={cfg.outbound.quiet_start} onChange={(e) => set('outbound.quiet_start', e.target.value)} /></Field>
                  <Field label="Quiet until"><input className="input" type="time" value={cfg.outbound.quiet_end} onChange={(e) => set('outbound.quiet_end', e.target.value)} /></Field>
                  <Field label="Call attempts"><select className="select" value={cfg.outbound.max_attempts} onChange={(e) => set('outbound.max_attempts', Number(e.target.value))}>{[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}</select></Field>
                </div>
                <p className="tiny muted mt-8">Unanswered calls are retried after {cfg.outbound.retry_minutes} minutes, then sent as a message.</p>
              </div>

              <div className="card card-pad">
                <h3 className="mb-8 row"><ShieldAlert size={16} />Urgent matters</h3>
                <Field label="Words that mean “alert me now”" hint="Separate with commas."><input className="input" value={cfg.escalation.keywords.join(', ')} onChange={(e) => set('escalation.keywords', e.target.value.split(',').map((s) => s.trim()).filter(Boolean))} /></Field>
                <Row title="Send me an urgent alert"><Switch checked={cfg.escalation.notify_lawyer} onChange={(v) => set('escalation.notify_lawyer', v)} label="Urgent alerts" /></Row>
              </div>
              {dirty && (
                <div className="sticky-save"><span>You have unsaved changes</span><div className="row"><button className="btn btn-ghost" onClick={() => setCfg(structuredClone(data.config))}>Discard</button><button className="btn" onClick={save} disabled={saving}>{saving && <span className="spinner" />}Save changes</button></div></div>
              )}
            </div>
            <div style={{ position: 'sticky', top: 84 }}><Preview name={cfg.persona.name} /><p className="tiny muted mt-8">Save changes before testing them here.</p></div>
          </div>
        )}
      </div>
    </div>
  )
}
