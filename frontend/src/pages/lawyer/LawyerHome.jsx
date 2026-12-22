import { Link } from 'react-router-dom'
import { ArrowRight, Bot, CalendarDays, CheckCircle2, Circle, Gavel, Inbox, Phone, Users, Video } from 'lucide-react'
import { askLegalAI } from '../../components/AIChatBar'
import { Empty, ErrorState, PageLoader, StageBar, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { fmtTime, relativeDay, timeAgo } from '../../lib/format'
import { useApi } from '../../lib/hooks'
import { useEvent } from '../../lib/realtime'

const ICON = { hearing: Gavel, appointment: Phone, meeting: Users }

function greeting() {
  const h = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hour12: false, timeZone: 'Asia/Kolkata' }).format(new Date()))
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

export function Agenda({ items, base }) {
  if (!items.length) return <Empty icon={CalendarDays} title="Nothing in the next 7 days" />
  return (
    <div className="list">
      {items.map((e) => {
        const Icon = e.kind === 'hearing' ? Gavel : e.meeting_mode === 'video' ? Video : ICON[e.kind] || CalendarDays
        return (
          <Link key={e.id} className="list-item clickable" to={e.case_id ? `${base}/cases/${e.case_id}` : `${base}/calendar`}>
            <div style={{ width: 76 }}><b className="small">{relativeDay(e.starts_at)}</b><div className="tiny muted">{fmtTime(e.starts_at)}</div></div>
            <Icon size={16} />
            <div className="grow"><b className="ellipsis small">{e.title}</b><div className="tiny muted ellipsis">{[e.with_name, e.location].filter(Boolean).join(' · ')}</div></div>
            {e.status === 'tentative' && <span className="badge">To confirm</span>}
          </Link>
        )
      })}
    </div>
  )
}

export default function LawyerHome() {
  const { user } = useAuth()
  const toast = useToast()
  const { data, error, loading, reload } = useApi('/dashboard')
  useEvent('calendar.updated', () => reload())
  useEvent('assistant.action', () => reload())
  useEvent('engagement.updated', () => reload())
  useEvent('task.updated', () => reload())
  if (loading) return <div className="page"><PageLoader /></div>
  if (error) return <div className="page"><ErrorState error={error} onRetry={reload} /></div>
  const s = data.stats
  const a = data.assistant
  const setAvailability = async (availability) => {
    try {
      await api('/lawyers/me/profile', { method: 'PATCH', body: { availability } })
      toast(availability === 'available' ? "You're available" : 'Availability updated')
      reload()
    } catch (e) { toast(e.message, { error: true }) }
  }
  const toggleTask = async (t) => {
    try {
      await api(`/tasks/${t.id}`, { method: 'PATCH', body: { status: 'done' } })
      reload()
    } catch (e) { toast(e.message, { error: true }) }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{greeting()}, {user.full_name.split(' ')[0]}</h1>
          <p>{data.today.length ? `You have ${data.today.length} thing${data.today.length > 1 ? 's' : ''} today.` : 'Your day is clear so far.'}</p>
        </div>
        <div className="row">
          <button className="btn" onClick={() => askLegalAI("What's on my schedule this week, and what should I prepare?")}><Bot />Brief me</button>
          <Link to="/lawyer/cases?new=1" className="btn btn-primary">New case</Link>
        </div>
      </div>

      <div className="grid-4">
        <Link to="/lawyer/requests" className="stat stat-link"><span className="lbl">New requests</span><span className="num">{s.pending_requests}</span></Link>
        <Link to="/lawyer/cases" className="stat stat-link"><span className="lbl">Open cases</span><span className="num">{s.open_cases}</span></Link>
        <Link to="/lawyer/tasks?view=hearings" className="stat stat-link"><span className="lbl">Hearings this week</span><span className="num">{s.hearings_this_week}</span></Link>
        <Link to="/lawyer/messages" className="stat stat-link"><span className="lbl">Unread messages</span><span className="num">{data.unread_messages}</span></Link>
      </div>

      <div className="grid-2 mt-24" style={{ gridTemplateColumns: 'minmax(0, 1.4fr) minmax(0, 1fr)', alignItems: 'start' }}>
        <div className="col gap-16">
          <div className="card">
            <div className="card-head"><h3>Next 7 days</h3><Link to="/lawyer/calendar" className="btn btn-ghost btn-sm">Calendar <ArrowRight /></Link></div>
            <Agenda items={data.upcoming} base="/lawyer" />
          </div>
          <div className="card">
            <div className="card-head"><h3>Practice tasks</h3>{s.overdue_tasks > 0 && <Link to="/lawyer/tasks?view=overdue&assignee=lawyer" className="badge badge-solid">{s.overdue_tasks} overdue</Link>}<Link to="/lawyer/tasks" className="btn btn-ghost btn-sm">All tasks <ArrowRight /></Link></div>
            {data.tasks.length === 0 ? <Empty icon={CheckCircle2} title="All done" /> : (
              <div className="list">
                {data.tasks.map((t) => (
                  <div key={t.id} className="list-item">
                    <button className="btn btn-ghost btn-icon btn-sm" onClick={() => toggleTask(t)} aria-label={`Complete ${t.title}`}><Circle /></button>
                    <div className="grow">
                      <div className="row gap-4"><b className="small ellipsis">{t.title}</b>{t.priority === 'high' && <span className="badge">High</span>}{t.created_by_assistant && <span className="badge"><Bot />From assistant</span>}</div>
                      <div className="tiny muted ellipsis">{t.case_title || 'General'}{t.due_at ? ` · due ${relativeDay(t.due_at)}, ${fmtTime(t.due_at)}` : ''}{t.overdue ? ' · overdue' : ''}{t.description ? ` · ${t.description}` : ''}</div>
                    </div>
                    {t.case_id && <Link to={`/lawyer/cases/${t.case_id}`} className="btn btn-ghost btn-sm">Open</Link>}
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="card">
            <div className="card-head"><h3>Active cases</h3><Link to="/lawyer/cases" className="btn btn-ghost btn-sm">All cases <ArrowRight /></Link></div>
            {data.cases.length === 0 ? <Empty icon={Inbox} title="No cases yet" /> : (
              <div className="list">
                {data.cases.map((c) => (
                  <Link key={c.id} to={`/lawyer/cases/${c.id}`} className="list-item clickable">
                    <div className="grow"><b className="small ellipsis">{c.title}</b><div className="tiny muted">{c.client?.name} · {c.stage_label}</div></div>
                    <div style={{ width: 120 }}><StageBar stages={Array.from({ length: Math.min(c.stage_count, 14) }, (_, i) => ({ key: i, state: i < c.stage_index - 1 ? 'done' : i === c.stage_index - 1 ? 'current' : '' }))} /></div>
                  </Link>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="col gap-16">
          <div className="card">
            <div className="card-head"><div className="row"><Bot size={16} /><h3>{a.name}</h3></div><Link to="/lawyer/assistant" className="btn btn-ghost btn-sm">Settings</Link></div>
            <div className="card-body col gap-12">
              <div className="row between">
                <div><b className="small">{a.status.answering_chats_now ? 'Covering for you now' : 'On standby'}</b>
                  <div className="tiny muted">{a.status.answering_chats_now ? 'Replying to clients and taking calls' : `Takes calls after ${a.status.calls_fallback_seconds || 25}s if you don't answer`}</div></div>
                <span className={`dot ${a.status.answering_chats_now ? 'on' : ''}`} />
              </div>
              <div className="segmented" style={{ width: '100%' }}>
                {[['available', 'Available'], ['busy', 'In court'], ['away', 'Away']].map(([v, l]) => (
                  <button key={v} className={a.status.availability === v ? 'on' : ''} style={{ flex: 1 }} onClick={() => setAvailability(v)}>{l}</button>
                ))}
              </div>
              <div className="row between small"><span className="muted">Handled this week</span><b>{s.assistant_actions_week}</b></div>
              <div className="row between small"><span className="muted">Reminders scheduled</span><b>{s.scheduled_reminders}</b></div>
            </div>
            {a.recent.length > 0 && (
              <div className="list" style={{ borderTop: '1px solid var(--line)' }}>
                {a.recent.map((r) => (
                  <div key={r.id} className="list-item" style={{ alignItems: 'flex-start' }}>
                    <div className="grow"><b className="small">{r.label}</b><div className="tiny muted clamp-2">{r.summary}</div></div>
                    <span className="tiny subtle nowrap">{timeAgo(r.created_at)}</span>
                  </div>
                ))}
              </div>
            )}
            <div className="card-body" style={{ borderTop: '1px solid var(--line)' }}><Link to="/lawyer/assistant?tab=activity" className="btn btn-sm btn-block">See everything it did</Link></div>
          </div>
          <div className="card card-pad">
            <div className="row between"><b>Active clients</b><b>{s.active_clients}</b></div>
            <Link to="/lawyer/clients" className="btn btn-sm btn-block mt-12"><Users />Manage clients</Link>
          </div>
        </div>
      </div>
    </div>
  )
}
