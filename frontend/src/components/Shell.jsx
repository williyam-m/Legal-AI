import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  FileSignature, Package, Workflow,
  Bell, BookOpen, Bot, Briefcase, CalendarDays, FileText, Home, Inbox, ListChecks, LogOut, Menu, MessageSquare, Moon,
  PenLine, Phone, Scale, Search, Settings, ShieldCheck, Sun, UserCog, UserRound, Users,
} from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { timeAgo } from '../lib/format'
import { useTheme } from '../lib/hooks'
import { useEvent } from '../lib/realtime'
import AIChatBar from './AIChatBar'
import { CallProvider } from './Calls'
import { Avatar, Logo, PageLoader, Popover, useToast } from './ui'

const LAWYER_NAV = [
  { to: '/lawyer', label: 'Home', icon: Home, end: true },
  { to: '/lawyer/requests', label: 'Requests', icon: Inbox, badge: 'requests' },
  { to: '/lawyer/clients', label: 'Clients', icon: Users },
  { to: '/lawyer/team', label: 'Team & handovers', icon: UserCog, badge: 'handovers' },
  { to: '/lawyer/cases', label: 'Cases', icon: Briefcase },
  { to: '/lawyer/tasks', label: 'Tasks', icon: ListChecks },
  { to: '/lawyer/calendar', label: 'Calendar', icon: CalendarDays },
  { to: '/lawyer/messages', label: 'Messages', icon: MessageSquare, badge: 'unread' },
  { to: '/lawyer/calls', label: 'Calls', icon: Phone },
  { to: '/lawyer/documents', label: 'Documents', icon: FileText },
  { section: 'Legal work' },
  { to: '/lawyer/drafts', label: 'Drafting', icon: PenLine },
  { to: '/lawyer/review', label: 'Review', icon: ShieldCheck },
  { to: '/lawyer/research', label: 'Research', icon: Scale },
  { to: '/lawyer/contracts', label: 'Contracts', icon: FileSignature },
  { to: '/lawyer/workflows', label: 'Workflows', icon: Workflow },
  { to: '/lawyer/dispatches', label: 'Dispatches', icon: Package },
  { section: 'Assistant' },
  { to: '/lawyer/assistant', label: 'My assistant', icon: Bot },
  { to: '/lawyer/guides', label: 'Law library', icon: BookOpen },
  { section: 'Account' },
  { to: '/lawyer/profile', label: 'Profile & practice', icon: UserRound },
]
const STAFF_HIDDEN = new Set(['/lawyer/profile'])
const CLIENT_NAV = [
  { to: '/client', label: 'Home', icon: Home, end: true },
  { to: '/client/find-lawyer', label: 'Find a lawyer', icon: Search },
  { to: '/client/lawyers', label: 'My lawyers', icon: Users },
  { to: '/client/cases', label: 'My cases', icon: Briefcase },
  { to: '/client/tasks', label: 'To do', icon: ListChecks },
  { to: '/client/calendar', label: 'Appointments', icon: CalendarDays },
  { to: '/client/messages', label: 'Messages', icon: MessageSquare, badge: 'unread' },
  { to: '/client/documents', label: 'Documents', icon: FileText },
  { to: '/client/drafts', label: 'Drafts for review', icon: PenLine },
  { section: 'Help' },
  { to: '/client/guides', label: 'Know your rights', icon: BookOpen },
  { to: '/client/settings', label: 'Settings', icon: Settings },
]

function useCounts(isLawyer) {
  const [counts, setCounts] = useState({ unread: 0, requests: 0, handovers: 0 })
  const load = async () => {
    const [u, r, h] = await Promise.all([
      api('/conversations/unread').catch(() => ({ unread: 0 })),
      isLawyer ? api('/engagements', { query: { status: 'requested' } }).catch(() => []) : Promise.resolve([]),
      isLawyer ? api('/handovers', { query: { status: 'requested' } }).catch(() => []) : Promise.resolve([]),
    ])
    setCounts({ unread: u.unread, requests: r.length, handovers: h.length })
  }
  useEffect(() => { load() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEvent('message.new', load)
  useEvent('conversation.read', load)
  useEvent('engagement.updated', load)
  useEvent('handover.updated', load)
  useEvent('legalai:counts', load)
  useEffect(() => {
    const h = () => load()
    window.addEventListener('legalai:counts', h)
    return () => window.removeEventListener('legalai:counts', h)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  return counts
}

function Notifications() {
  const [open, setOpen] = useState(false)
  const [data, setData] = useState({ items: [], unread: 0 })
  const toast = useToast()
  const load = () => api('/notifications').then(setData).catch(() => {})
  useEffect(() => { load() }, [])
  useEvent('notification.new', (n) => {
    setData((d) => ({ items: [n, ...d.items].slice(0, 30), unread: d.unread + 1 }))
    if (n.priority === 'high') toast(n.title)
  })
  const markAll = async () => {
    await api('/notifications/read', { method: 'POST', body: {} })
    setData((d) => ({ unread: 0, items: d.items.map((n) => ({ ...n, read: true })) }))
  }
  const openItem = (n) => {
    setOpen(false)
    if (!n.read) {
      api('/notifications/read', { method: 'POST', body: { ids: [n.id] } }).catch(() => {})
      setData((d) => ({ unread: Math.max(0, d.unread - 1), items: d.items.map((x) => (x.id === n.id ? { ...x, read: true } : x)) }))
    }
  }
  return (
    <div style={{ position: 'relative' }}>
      <button className="btn btn-ghost btn-icon bell" onClick={() => setOpen((o) => !o)} aria-label={`Notifications${data.unread ? `, ${data.unread} unread` : ''}`}>
        <Bell />
        {data.unread > 0 && <span className="badge-dot">{data.unread > 9 ? '9+' : data.unread}</span>}
      </button>
      <Popover open={open} onClose={() => setOpen(false)} className="notif-panel">
        <div className="row between" style={{ padding: '8px 10px' }}>
          <b>Notifications</b>
          {data.unread > 0 && <button className="btn btn-ghost btn-sm" onClick={markAll}>Mark all read</button>}
        </div>
        {data.items.length === 0 && <p className="muted small" style={{ padding: '20px 10px', textAlign: 'center' }}>You're all caught up.</p>}
        {data.items.map((n) => {
          const Item = n.link ? Link : 'button'
          return (
            <Item key={n.id} to={n.link || undefined} className={`notif ${n.read ? '' : 'unread'}`} onClick={() => openItem(n)}>
              {!n.read ? <span className="unread-dot" /> : <span style={{ width: 7 }} />}
              <div className="grow">
                <div className="t small">{n.title}</div>
                {n.body && <div className="tiny muted clamp-2">{n.body}</div>}
                <div className="tiny subtle mt-4">{timeAgo(n.created_at)}</div>
              </div>
            </Item>
          )
        })}
      </Popover>
    </div>
  )
}

function AssistantStatus() {
  const [status, setStatus] = useState(null)
  const load = () => api('/assistant/status').then(setStatus).catch(() => {})
  useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t) }, [])
  if (!status) return null
  const on = status.answering_chats_now || status.answering_calls_now
  return (
    <NavLink to="/lawyer/assistant" className="assistant-pill">
      <Bot size={16} />
      <div className="grow">
        <div className="strong">{on ? 'Assistant is covering' : 'Assistant on standby'}</div>
        <div className="tiny muted">{on ? 'Answering clients while you are away' : 'Takes over when you are away'}</div>
      </div>
      <span className={`dot ${on ? 'on' : ''}`} />
    </NavLink>
  )
}

export default function Shell() {
  const { user, isLawyer, isStaff, logout } = useAuth()
  const [theme, toggleTheme] = useTheme()
  const [navOpen, setNavOpen] = useState(false)
  const [menu, setMenu] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const counts = useCounts(isLawyer)
  // Support staff work the same client workspace; only lawyers have a public directory profile.
  const nav = isLawyer ? (isStaff ? [...LAWYER_NAV.filter((n) => !STAFF_HIDDEN.has(n.to)), { to: '/lawyer/account', label: 'Account', icon: Settings }] : LAWYER_NAV) : CLIENT_NAV
  useEffect(() => { setNavOpen(false) }, [location.pathname])

  const current = nav.filter((n) => n.to).sort((a, b) => b.to.length - a.to.length)
    .find((n) => (n.end ? location.pathname === n.to : location.pathname.startsWith(n.to)))

  return (
    <CallProvider>
      <div className={`shell ${navOpen ? 'nav-open' : ''}`} onClick={(e) => { if (navOpen && e.target === e.currentTarget) setNavOpen(false) }}>
        <aside className="sidebar" aria-label="Main navigation">
          <NavLink to={isLawyer ? '/lawyer' : '/client'}><Logo /></NavLink>
          <nav className="sidebar-links">
            {nav.map((item, i) => (item.section
              ? <div key={i} className="nav-label">{item.section}</div>
              : (
                <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                  <item.icon />{item.label}
                  {item.badge && counts[item.badge] > 0 && <span className="count">{counts[item.badge]}</span>}
                </NavLink>
              )))}
          </nav>
          <div className="sidebar-foot">
            {isLawyer && <AssistantStatus />}
            <div style={{ position: 'relative' }}>
              <div className="me" role="button" tabIndex={0} onClick={() => setMenu((m) => !m)} onKeyDown={(e) => { if (e.key === 'Enter') setMenu(true) }}>
                <Avatar name={user.full_name} initials={user.initials} size="sm" ink />
                <div className="grow">
                  <div className="small strong ellipsis">{user.display_name}</div>
                  <div className="tiny muted ellipsis">{isLawyer ? `${isStaff ? 'Support team · ' : ''}${user.practice?.name || ''}` : user.email}</div>
                </div>
              </div>
              <Popover open={menu} onClose={() => setMenu(false)} style={{ bottom: 52, left: 0 }}>
                <button className="menu-item" onClick={() => { setMenu(false); navigate(isLawyer ? (isStaff ? '/lawyer/account' : '/lawyer/profile') : '/client/settings') }}><Settings />Settings</button>
                <button className="menu-item" onClick={toggleTheme}>{theme === 'dark' ? <Sun /> : <Moon />}{theme === 'dark' ? 'Light mode' : 'Dark mode'}</button>
                <hr style={{ margin: '4px 0' }} />
                <button className="menu-item" onClick={async () => { await logout(); navigate('/') }}><LogOut />Sign out</button>
              </Popover>
            </div>
          </div>
        </aside>
        <div className="main">
          <header className="topbar">
            <button className="btn btn-ghost btn-icon menu-btn" onClick={() => setNavOpen(true)} aria-label="Open menu"><Menu /></button>
            <span className="title">{current?.label}</span>
            <div className="grow" />
            <button className="btn btn-ghost btn-icon" onClick={toggleTheme} aria-label="Toggle dark mode">{theme === 'dark' ? <Sun /> : <Moon />}</button>
            <Notifications />
          </header>
          <Suspense fallback={<div className="page"><PageLoader /></div>}><Outlet /></Suspense>
        </div>
      </div>
      <AIChatBar />
    </CallProvider>
  )
}
