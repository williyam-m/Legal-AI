import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowRight, Briefcase, Scale, UserRound } from 'lucide-react'
import { StateDistrictFields } from '../../components/LocationPicker'
import { Field, Logo } from '../../components/ui'
import { api } from '../../lib/api'
import { homeFor, useAuth } from '../../lib/auth'
import { useCatalog } from '../../lib/hooks'

function AuthFrame({ children, quote }) {
  return (
    <div className="auth-wrap">
      <aside className="auth-side">
        <Link to="/" style={{ color: 'inherit' }}><Logo /></Link>
        <div>
          <Scale size={32} style={{ opacity: 0.7, marginBottom: 20 }} />
          <p className="serif" style={{ fontSize: 34, lineHeight: 1.2, maxWidth: 440 }}>{quote}</p>
        </div>
        <p className="small" style={{ opacity: 0.6 }}>Emergency: 112 · Free legal aid: 15100</p>
      </aside>
      <main className="auth-main"><div className="auth-card">{children}</div></main>
    </div>
  )
}

export function SignIn() {
  const [meta, setMeta] = useState(null)
  useEffect(() => { api('/health/meta').then(setMeta).catch(() => {}) }, [])
  const demo = meta?.demo
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e?.preventDefault()
    setBusy(true); setError('')
    try {
      const user = await login(email, password)
      navigate(params.get('next') || homeFor(user), { replace: true })
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return (
    <AuthFrame quote="“Justice delayed is justice denied.” Let's keep yours on track.">
      <div>
        <h1 style={{ fontSize: 28 }}>Welcome back</h1>
        <p className="muted mt-4">Sign in to continue to your dashboard.</p>
      </div>
      <form className="col gap-12" onSubmit={submit}>
        <Field label="Email"><input className="input" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Password"><input className="input" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {error && <span className="error-text">{error}</span>}
        <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy && <span className="spinner" />}Sign in</button>
      </form>
      <p className="small muted">New here? <Link className="link" to="/signup">Create an account</Link></p>
      {demo && (
        <div className="card card-pad" style={{ background: 'var(--bg-soft)' }}>
          <b className="small">Try a demo account</b>
          <p className="tiny muted mt-4">Pick one to fill in the sign-in details.</p>
          <div className="col gap-4 mt-8">
            {demo.accounts.map((a) => (
              <button key={a.email} type="button" className="btn btn-sm" style={{ justifyContent: 'space-between' }}
                onClick={() => { setEmail(a.email); setPassword(demo.password) }}>{a.label}<ArrowRight /></button>
            ))}
          </div>
        </div>
      )}
    </AuthFrame>
  )
}

export function SignUp() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const catalog = useCatalog()
  const [role, setRole] = useState(params.get('role') === 'lawyer' ? 'lawyer' : 'client')
  const [f, setF] = useState({
    full_name: '', email: '', phone: '', password: '', state: 'Tamil Nadu', district: 'Chennai', preferred_language: 'en',
    practice_areas: [], languages: ['en', 'ta'], bar_council: '', enrolment_number: '', enrolment_year: '', firm_name: '', consultation_fee: '',
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (patch) => setF((x) => ({ ...x, ...patch }))
  const toggle = (key, value) => set({ [key]: f[key].includes(value) ? f[key].filter((v) => v !== value) : [...f[key], value] })

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true); setError('')
    const payload = { role, full_name: f.full_name, email: f.email, phone: f.phone || null, password: f.password, state: f.state, district: f.district, preferred_language: f.preferred_language }
    if (role === 'lawyer') {
      Object.assign(payload, {
        practice_areas: f.practice_areas, languages: f.languages, bar_council: f.bar_council || null,
        enrolment_number: f.enrolment_number || null, enrolment_year: f.enrolment_year ? Number(f.enrolment_year) : null,
        firm_name: f.firm_name || null, consultation_fee: f.consultation_fee ? Number(f.consultation_fee) : null,
      })
    }
    try {
      const user = await register(payload)
      navigate(params.get('next') || (user.role === 'lawyer' ? '/lawyer/assistant?welcome=1' : '/client'), { replace: true })
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  return (
    <AuthFrame quote={role === 'lawyer' ? 'Spend your time on the law. Let your assistant handle the follow-ups.' : 'Find the right lawyer, and always know where your case stands.'}>
      <div>
        <h1 style={{ fontSize: 28 }}>Create your account</h1>
        <p className="muted mt-4">It takes about a minute.</p>
      </div>
      <div className="role-pick">
        <button type="button" className={role === 'client' ? 'on' : ''} onClick={() => setRole('client')}><UserRound /><b>I need legal help</b><span className="tiny muted">Find and work with a lawyer</span></button>
        <button type="button" className={role === 'lawyer' ? 'on' : ''} onClick={() => setRole('lawyer')}><Briefcase /><b>I'm a lawyer</b><span className="tiny muted">Manage clients and cases</span></button>
      </div>
      <form className="col gap-12" onSubmit={submit}>
        <Field label="Full name"><input className="input" required autoComplete="name" value={f.full_name} onChange={(e) => set({ full_name: e.target.value })} /></Field>
        <div className="grid-2">
          <Field label="Email"><input className="input" type="email" required autoComplete="email" value={f.email} onChange={(e) => set({ email: e.target.value })} /></Field>
          <Field label={`Mobile number${role === 'lawyer' ? '' : ' (optional)'}`}><input className="input" type="tel" inputMode="tel" required={role === 'lawyer'} placeholder="98400 12345" value={f.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
        </div>
        <Field label="Password" hint="At least 8 characters, with a letter and a number"><input className="input" type="password" required minLength={8} autoComplete="new-password" value={f.password} onChange={(e) => set({ password: e.target.value })} /></Field>
        <StateDistrictFields state={f.state} district={f.district} required onChange={(v) => set(v)} />
        <Field label="Preferred language">
          <select className="select" value={f.preferred_language} onChange={(e) => set({ preferred_language: e.target.value })}>
            {(catalog?.languages || [{ code: 'en', label: 'English' }]).map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
        </Field>
        {role === 'lawyer' && (
          <>
            <hr />
            <Field label="Areas of practice">
              <div className="chips">
                {catalog?.practice_areas.map((p) => (
                  <button type="button" key={p.key} className={`chip ${f.practice_areas.includes(p.key) ? 'on' : ''}`} onClick={() => toggle('practice_areas', p.key)}>{p.label}</button>
                ))}
              </div>
            </Field>
            <Field label="Languages you speak with clients">
              <div className="chips">
                {catalog?.languages.slice(0, 10).map((l) => (
                  <button type="button" key={l.code} className={`chip ${f.languages.includes(l.code) ? 'on' : ''}`} onClick={() => toggle('languages', l.code)}>{l.label}</button>
                ))}
              </div>
            </Field>
            <div className="grid-2">
              <Field label="Bar Council"><input className="input" placeholder="Bar Council of Tamil Nadu & Puducherry" value={f.bar_council} onChange={(e) => set({ bar_council: e.target.value })} /></Field>
              <Field label="Enrolment number"><input className="input" placeholder="MS/1234/2015" value={f.enrolment_number} onChange={(e) => set({ enrolment_number: e.target.value })} /></Field>
              <Field label="Year of enrolment"><input className="input" type="number" min="1950" max="2100" value={f.enrolment_year} onChange={(e) => set({ enrolment_year: e.target.value })} /></Field>
              <Field label="Consultation fee (₹)"><input className="input" type="number" min="0" value={f.consultation_fee} onChange={(e) => set({ consultation_fee: e.target.value })} /></Field>
            </div>
            <Field label="Firm name (optional)" hint="Leave empty if you practise on your own"><input className="input" value={f.firm_name} onChange={(e) => set({ firm_name: e.target.value })} /></Field>
          </>
        )}
        {error && <span className="error-text">{error}</span>}
        <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy && <span className="spinner" />}Create account</button>
        <p className="tiny muted">By continuing you agree that information on Legal AI is general in nature and not legal advice.</p>
      </form>
      <p className="small muted">Already have an account? <Link className="link" to="/signin">Sign in</Link></p>
    </AuthFrame>
  )
}

export function AcceptInvite() {
  const { token } = useParams()
  const { acceptInvite } = useAuth()
  const navigate = useNavigate()
  const [info, setInfo] = useState(null)
  const [error, setError] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api(`/auth/invite/${token}`).then(setInfo).catch((e) => setError(e.message)) }, [token])
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setError('')
    try { const u = await acceptInvite(token, password); navigate(homeFor(u), { replace: true }) } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return (
    <AuthFrame quote="You have been invited to Legal AI. Set a password to get started.">
      <h1 style={{ fontSize: 28 }}>Set up your account</h1>
      {info ? (
        <form className="col gap-12" onSubmit={submit}>
          <p className="muted">Welcome, <b>{info.full_name}</b>. Choose a password for <b>{info.email}</b>.</p>
          <Field label="Password" hint="At least 8 characters, with a letter and a number"><input className="input" type="password" minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          {error && <span className="error-text">{error}</span>}
          <button className="btn btn-primary btn-lg" disabled={busy}>Continue</button>
        </form>
      ) : error ? <p className="error-text">{error}</p> : <span className="spinner" />}
    </AuthFrame>
  )
}
