import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { useAuth } from '../auth'
import { Brand } from '../components/ui'

const GoogleG = () => (
  <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.6-.4-3.9z"/>
    <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/>
    <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/>
    <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z"/>
  </svg>
)

export default function Login({ mode }) {
  const { user, system, login, signup } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  const [f, setF] = useState({ name: '', organization: '', email: '', password: '' })
  const [err, setErr] = useState(() => new URLSearchParams(window.location.search).get('error') || '')
  const [busy, setBusy] = useState(false)
  const isUp = mode === 'signup'
  if (user) return <Navigate to={loc.state?.from || '/'} replace />

  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const submit = async (e) => {
    e.preventDefault(); setErr(''); setBusy(true)
    try {
      if (isUp) await signup(f)
      else await login(f.email, f.password)
      nav(loc.state?.from || '/', { replace: true })
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="auth">
      <div className="art" style={{ backgroundImage: 'url(/img/hero-team.jpg)' }}>
        <div className="over">
          <Brand size={32} white />
          <div>
            <h2>From space.<br />For Earth.</h2>
            <p>Orbital data, aerial mapping, field validation, sensor telemetry and structured evidence, in one pipeline for Indonesia's carbon and ecosystems.</p>
          </div>
        </div>
      </div>
      <div className="form">
        <form className="box" onSubmit={submit}>
          <Brand size={28} />
          <h1>{isUp ? 'Create your account' : 'Sign in'}</h1>
          <p className="lead">{isUp ? 'Start screening carbon and ecosystem data in minutes.' : 'Welcome back to the NusaCarbon Private Technologies platform.'}</p>
          {err && <div className="error-text">{err}</div>}
          {system?.google_sign_in && (
            <>
              <a className="btn btn-google btn-block" href="/api/auth/google/start"><GoogleG /> Continue with Google</a>
              <div className="or"><span>or {isUp ? 'sign up' : 'sign in'} with email</span></div>
            </>
          )}
          {isUp && (
            <>
              <div className="field"><label>Full name</label><input className="input" value={f.name} onChange={set('name')} autoFocus required /></div>
              <div className="field"><label>Organisation <span className="faint">(optional)</span></label><input className="input" value={f.organization} onChange={set('organization')} /></div>
            </>
          )}
          <div className="field"><label>Email</label><input className="input" type="email" value={f.email} onChange={set('email')} autoFocus={!isUp} required autoComplete="email" /></div>
          <div className="field"><label>Password</label><input className="input" type="password" value={f.password} onChange={set('password')} required minLength={isUp ? 8 : 1} autoComplete={isUp ? 'new-password' : 'current-password'} placeholder={isUp ? 'At least 8 characters' : ''} /></div>
          <button className="btn btn-primary btn-block" disabled={busy} style={{ marginTop: 8 }}>
            {busy ? 'Please wait…' : isUp ? 'Create account' : 'Continue'} {!busy && <ArrowRight size={16} />}
          </button>
          <div className="switch">
            {isUp ? <>Already have an account? <Link to="/login">Sign in</Link></> : <>New to NusaCarbon? <Link to="/signup">Create an account</Link></>}
          </div>
          <div className="legal">© {new Date().getFullYear()} NusaCarbon Private Technologies · Digital MRV Platform<br />Screening estimates, not verified credits</div>
        </form>
      </div>
    </div>
  )
}
