import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowRight, Briefcase, Check, UserRound } from 'lucide-react'
import { Field } from '../../components/ui'
import { joinEarlyAccess } from '../../lib/earlyAccess'

export default function EarlyAccess() {
  const [params] = useSearchParams()
  const [f, setF] = useState({ name: '', email: '', userType: params.get('role') === 'lawyer' ? 'lawyer' : 'user', website: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const set = (patch) => setF((x) => ({ ...x, ...patch }))

  const submit = async (e) => {
    e.preventDefault()
    // Honeypot: real visitors never see or fill this field.
    if (f.website) { setDone(true); return }
    setBusy(true); setError('')
    try {
      await joinEarlyAccess({ name: f.name, email: f.email, userType: f.userType })
      setDone(true)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  return (
    <section className="band early-access" style={{ borderTop: 0 }}>
      <div className="container narrow">
        <div className="center">
          <span className="eyebrow"><b>Soon</b>We're opening Legal AI to the first users</span>
          <h1 className="h2" style={{ margin: '18px auto 0' }}>Legal help is <span className="serif">coming soon.</span></h1>
          <p className="lede">Sign up for early access and we'll let you know about the launch.</p>
        </div>

        <div className="card card-pad early-access-card">
          {done ? (
            <div className="col gap-12 center" role="status">
              <Check size={32} style={{ margin: '0 auto' }} />
              <h2 style={{ fontSize: 22 }}>You're signed up for early access</h2>
              <p className="muted">Thanks, {f.name.trim().split(' ')[0] || 'there'}. We'll email {f.email.trim().toLowerCase()} about the launch.</p>
              <div className="row gap-8 wrap" style={{ justifyContent: 'center', marginTop: 8 }}>
                <Link to="/guides" className="btn btn-lg">Know your rights</Link>
                <Link to="/" className="btn btn-lg">Back to home</Link>
              </div>
            </div>
          ) : (
            <form className="col gap-12" onSubmit={submit}>
              <div className="role-pick" role="radiogroup" aria-label="I am a">
                <button type="button" role="radio" aria-checked={f.userType === 'user'} className={f.userType === 'user' ? 'on' : ''} onClick={() => set({ userType: 'user' })}>
                  <UserRound /><b>User</b><span className="tiny muted">I need legal help</span>
                </button>
                <button type="button" role="radio" aria-checked={f.userType === 'lawyer'} className={f.userType === 'lawyer' ? 'on' : ''} onClick={() => set({ userType: 'lawyer' })}>
                  <Briefcase /><b>Lawyer</b><span className="tiny muted">I want to manage my practice</span>
                </button>
              </div>
              <Field label="Name"><input className="input" required maxLength={120} autoComplete="name" value={f.name} onChange={(e) => set({ name: e.target.value })} /></Field>
              <Field label="Email address"><input className="input" type="email" required maxLength={254} autoComplete="email" value={f.email} onChange={(e) => set({ email: e.target.value })} /></Field>
              <input type="text" name="website" tabIndex={-1} autoComplete="off" aria-hidden="true" className="hp-field" value={f.website} onChange={(e) => set({ website: e.target.value })} />
              {error && <span className="error-text" role="alert">{error}</span>}
              <button className="btn btn-primary btn-lg btn-block" disabled={busy}>{busy && <span className="spinner" />}Get early access <ArrowRight /></button>
              <p className="tiny muted center">We'll only use your details to tell you about the launch.</p>
            </form>
          )}
        </div>
      </div>
    </section>
  )
}
