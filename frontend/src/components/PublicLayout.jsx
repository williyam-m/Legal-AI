import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { Moon, Sun } from 'lucide-react'
import { homeFor, useAuth } from '../lib/auth'
import { useTheme } from '../lib/hooks'
import { Logo } from './ui'

function AccountActions() {
  const { user } = useAuth()
  return user ? (
    <Link to={homeFor(user)} className="btn btn-primary">Open dashboard</Link>
  ) : (
    <>
      <Link to="/signin" className="btn btn-ghost hide-sm">Sign in</Link>
      <Link to="/signup" className="btn btn-primary">Get started</Link>
    </>
  )
}

// In early access mode there is no auth provider: only landing links, guides and the early access CTA are shown.
export function SiteHeader({ earlyAccess = false }) {
  const [theme, toggleTheme] = useTheme()
  const [scrolled, setScrolled] = useState(false)
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8)
    on()
    window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [])
  return (
    <header className={`site-head ${scrolled ? 'scrolled' : ''}`}>
      <div className="container inner">
        <Link to="/" aria-label="Legal AI home"><Logo /></Link>
        <nav className="site-nav">
          <NavLink to="/for-clients" className={({ isActive }) => (isActive ? 'on' : '')}>For clients</NavLink>
          <NavLink to="/for-lawyers" className={({ isActive }) => (isActive ? 'on' : '')}>For lawyers</NavLink>
          {!earlyAccess && <NavLink to="/lawyers" className={({ isActive }) => (isActive ? 'on' : '')}>Find a lawyer</NavLink>}
          <NavLink to="/guides" className={({ isActive }) => (isActive ? 'on' : '')}>Know your rights</NavLink>
        </nav>
        <div className="grow" />
        <button className="btn btn-ghost btn-icon" onClick={toggleTheme} aria-label="Toggle dark mode">{theme === 'dark' ? <Sun /> : <Moon />}</button>
        {earlyAccess ? <Link to="/early-access" className="btn btn-primary">Get early access</Link> : <AccountActions />}
      </div>
    </header>
  )
}

export function SiteFooter({ earlyAccess = false }) {
  return (
    <footer className="site-foot">
      <div className="container">
        <div className="cols">
          <div>
            <Logo />
            <p className="mt-8" style={{ maxWidth: 320 }}>Find the right lawyer near you, and stay on top of your matter from the first consultation to the final order.</p>
          </div>
          {earlyAccess ? (
            <>
              <div>
                <h5>Clients</h5>
                <Link to="/for-clients">How it works</Link>
                <Link to="/guides">Know your rights</Link>
                <Link to="/early-access">Get early access</Link>
              </div>
              <div>
                <h5>Lawyers</h5>
                <Link to="/for-lawyers">Why Legal AI</Link>
                <Link to="/early-access?role=lawyer">Get early access</Link>
              </div>
            </>
          ) : (
            <>
              <div>
                <h5>Clients</h5>
                <Link to="/for-clients">How it works</Link>
                <Link to="/lawyers">Find a lawyer</Link>
                <Link to="/guides">Know your rights</Link>
              </div>
              <div>
                <h5>Lawyers</h5>
                <Link to="/for-lawyers">Why Legal AI</Link>
                <Link to="/signup?role=lawyer">Join as a lawyer</Link>
                <Link to="/signin">Sign in</Link>
              </div>
            </>
          )}
          <div>
            <h5>Helplines</h5>
            <a href="tel:112">Emergency · 112</a>
            <a href="tel:15100">Free legal aid · 15100</a>
            <a href="tel:1930">Cyber fraud · 1930</a>
            <a href="tel:181">Women helpline · 181</a>
          </div>
        </div>
        <p className="disclaimer">
          Legal AI connects people with independent advocates and provides general legal information about Indian law.
          It is not a law firm and the information on this site is not legal advice. Lawyer listings are not advertisements
          or solicitation; information is provided at the user's request, in keeping with the Bar Council of India rules.
          © {new Date().getFullYear()} Legal AI.
        </p>
      </div>
    </footer>
  )
}

export default function PublicLayout({ earlyAccess = false }) {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return (
    <>
      <SiteHeader earlyAccess={earlyAccess} />
      <main><Outlet /></main>
      <SiteFooter earlyAccess={earlyAccess} />
    </>
  )
}
