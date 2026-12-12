import { useState } from 'react'
import { api, formatApiError } from '../api'
import PasswordField from '../components/PasswordField'

export default function AuthPage({
  onAuthed,
}: {
  onAuthed: () => void
}) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [health, setHealth] = useState<string | null>(null)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const res =
        mode === 'login'
          ? await api.login(email, password)
          : await api.register(email, password, name)
      localStorage.setItem('incidentlens_token', res.access_token)
      localStorage.setItem('incidentlens_org', JSON.stringify(res.org))
      onAuthed()
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setBusy(false)
    }
  }

  const checkHealth = async () => {
    try {
      const h = await api.health()
      setHealth(`API reachable — v${h.version}, LLM mode: ${h.llm_mode}`)
    } catch {
      setHealth('API unreachable — start the backend first (see README).')
    }
  }

  return (
    <div className="auth-page">
      <div className="card auth-card">
        <div className="auth-brand">
          <span className="brand-mark">I</span>
          <div>
            <div className="brand-name">IncidentLens</div>
            <div className="brand-sub">Autonomous SRE investigation</div>
          </div>
        </div>

        <h1>{mode === 'login' ? 'Sign in to your workspace' : 'Create your workspace'}</h1>
        <p className="sub">
          {mode === 'login'
            ? 'Investigate incidents, review root causes, approve fixes.'
            : 'Registering creates your personal workspace — you are its owner.'}
        </p>

        {error && (
          <div className="alert error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={submit}>
          {mode === 'register' && (
            <div className="field">
              <label htmlFor="auth-name">Full name</label>
              <input
                id="auth-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                autoComplete="name"
                placeholder="Ada Lovelace"
                required
              />
            </div>
          )}
          <div className="field">
            <label htmlFor="auth-email">Email</label>
            <input
              id="auth-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
              placeholder="you@company.com"
              required
            />
          </div>
          <PasswordField
            id="auth-password"
            label="Password"
            value={password}
            onChange={setPassword}
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            placeholder={mode === 'register' ? 'At least 8 characters' : 'Your password'}
            minLength={mode === 'register' ? 8 : 1}
            hint={mode === 'register' ? 'Minimum 8 characters.' : undefined}
          />
          <button className="primary" type="submit" disabled={busy} style={{ width: '100%' }}>
            {busy ? 'Working…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </form>

        <div className="auth-foot">
          {mode === 'login' ? (
            <>
              No account yet?{' '}
              <button type="button" onClick={() => { setMode('register'); setError('') }}>
                Create one
              </button>
            </>
          ) : (
            <>
              Already have an account?{' '}
              <button type="button" onClick={() => { setMode('login'); setError('') }}>
                Sign in
              </button>
            </>
          )}
        </div>

        <div className="auth-status">
          <button type="button" className="ghost sm" onClick={checkHealth}>
            Check API connection
          </button>
          {health && <div style={{ marginTop: 6 }}>{health}</div>}
        </div>
      </div>
    </div>
  )
}
