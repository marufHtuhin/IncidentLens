import { useCallback, useEffect, useState } from 'react'
import {
  api,
  formatApiError,
  orgStore,
  setOnUnauthorized,
  tokenStore,
  type BillingStatus,
  type Incident,
  type Monitor,
  type Org,
  type User,
} from './api'
import { PAGE_TITLES, Sidebar, Topbar, type Page } from './components/Layout'
import AuthPage from './pages/Auth'
import Overview from './pages/Overview'
import IncidentsPage from './pages/Incidents'
import IncidentDetail from './pages/IncidentDetail'
import MonitorsPage from './pages/Monitors'
import MonitorDetail from './pages/MonitorDetail'
import BillingPage from './pages/Billing'
import SettingsPage from './pages/Settings'

const DARK_KEY = 'incidentlens_theme'

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [orgs, setOrgs] = useState<Org[]>([])
  const [activeOrg, setActiveOrg] = useState<Org | null>(null)
  const [page, setPage] = useState<Page>('overview')
  const [selectedIncident, setSelectedIncident] = useState<string | null>(null)
  const [selectedMonitor, setSelectedMonitor] = useState<string | null>(null)
  const [incidents, setIncidents] = useState<Incident[]>([])
  const [monitors, setMonitors] = useState<Monitor[]>([])
  const [billing, setBilling] = useState<BillingStatus | null>(null)
  const [llmMode, setLlmMode] = useState('template')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [booting, setBooting] = useState(true)
  const [dark, setDark] = useState(() => localStorage.getItem(DARK_KEY) === 'dark')

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light')
    localStorage.setItem(DARK_KEY, dark ? 'dark' : 'light')
  }, [dark])

  const logout = useCallback(() => {
    tokenStore.clear()
    setUser(null)
    setOrgs([])
    setActiveOrg(null)
    setIncidents([])
    setMonitors([])
    setBilling(null)
    setPage('overview')
  }, [])

  useEffect(() => {
    setOnUnauthorized(() => logout())
    return () => setOnUnauthorized(null)
  }, [logout])

  const refreshData = useCallback(async () => {
    try {
      const [incs, mons, bill] = await Promise.all([
        api.listIncidents(),
        api.listMonitors(),
        api.billing(),
      ])
      setIncidents(incs)
      setMonitors(mons)
      setBilling(bill)
      setError('')
    } catch (e) {
      setError(formatApiError(e))
    }
  }, [])

  const bootstrap = useCallback(async () => {
    setBooting(true)
    try {
      const [me, health] = await Promise.all([
        api.me(),
        api.health().catch(() => null),
      ])
      if (health) setLlmMode(health.llm_mode)
      setUser(me.user)
      setOrgs(me.orgs)
      const stored = orgStore.get()
      const active = (stored && me.orgs.find((o) => o.id === stored.id)) || me.orgs[0]
      if (active) {
        setActiveOrg(active)
        orgStore.set(active)
      }
      await refreshData()
    } catch {
      // No valid session — stay on the login page.
      tokenStore.clear()
      setUser(null)
    } finally {
      setBooting(false)
    }
  }, [refreshData])

  useEffect(() => {
    if (tokenStore.get()) {
      bootstrap()
    } else {
      setBooting(false)
    }
  }, [bootstrap])

  const navigate = (p: Page) => {
    setPage(p)
    if (p !== 'incident') setSelectedIncident(null)
    if (p !== 'monitor') setSelectedMonitor(null)
    setError('')
  }

  const openIncident = (id: string) => {
    setSelectedIncident(id)
    setPage('incident')
  }

  const openMonitor = (id: string) => {
    setSelectedMonitor(id)
    setPage('monitor')
  }

  const switchOrg = async (orgId: string) => {
    if (orgId === activeOrg?.id) return
    setBusy(true)
    setError('')
    try {
      const res = await api.switchOrg(orgId)
      tokenStore.set(res.access_token)
      orgStore.set(res.org)
      setActiveOrg(res.org)
      setUser(res.user)
      setOrgs((prev) =>
        prev.some((o) => o.id === res.org.id) ? prev : [...prev, res.org],
      )
      await refreshData()
      navigate('overview')
    } catch (e) {
      setError(formatApiError(e))
    } finally {
      setBusy(false)
    }
  }


  if (booting) {
    return (
      <div className="auth-page">
        <p className="muted">Loading IncidentLens…</p>
      </div>
    )
  }

  if (!user || !activeOrg) {
    return <AuthPage onAuthed={bootstrap} />
  }

  const openCount = incidents.filter(
    (i) => i.status === 'open' || i.status === 'investigating',
  ).length

  return (
    <div className="shell">
      <Sidebar
        user={user}
        orgs={orgs}
        activeOrg={activeOrg}
        page={page}
        openIncidents={openCount}
        onNavigate={navigate}
        onSwitchOrg={switchOrg}
        onLogout={logout}
      />

      <div className="main">
        <Topbar
          title={PAGE_TITLES[page]}
          llmMode={llmMode}
          dark={dark}
          onToggleDark={() => setDark((v) => !v)}
        />

        <div className={`content ${page === 'overview' ? 'wide' : ''}`}>
          {error && (
            <div className="alert error" role="alert">
              {error}
              <button
                className="ghost sm"
                onClick={() => setError('')}
                style={{ float: 'right' }}
              >
                Dismiss
              </button>
            </div>
          )}
          {busy && page !== 'overview' && <p className="muted small">Working…</p>}

          {page === 'overview' && (
            <Overview
              incidents={incidents}
              monitors={monitors}
              billing={billing}
              onNavigate={navigate}
              onOpenIncident={openIncident}
            />
          )}

          {page === 'incidents' && (
            <IncidentsPage
              incidents={incidents}
              onOpenIncident={openIncident}
              onRefresh={refreshData}
            />
          )}

          {page === 'incident' && selectedIncident && (
            <IncidentDetail
              incidentId={selectedIncident}
              userName={user.name}
              onBack={() => navigate('incidents')}
              onChanged={refreshData}
            />
          )}

          {page === 'monitors' && (
            <MonitorsPage
              monitors={monitors}
              onOpenMonitor={openMonitor}
              onRefresh={refreshData}
            />
          )}

          {page === 'monitor' && selectedMonitor && (
            <MonitorDetail
              monitorId={selectedMonitor}
              onBack={() => navigate('monitors')}
              onChanged={refreshData}
              onOpenIncident={openIncident}
            />
          )}

          {page === 'billing' && <BillingPage billing={billing} />}

          {page === 'settings' && (
            <SettingsPage
              user={user}
              orgs={orgs}
              activeOrg={activeOrg}
              onOrgChanged={bootstrap}
              onSwitchOrg={switchOrg}
            />
          )}
        </div>

        <div className="footer-note">
          IncidentLens v3.0.0 — the agent proposes, a human decides. Approval records a
          decision only — no action is ever applied by the agent.
        </div>
      </div>
    </div>
  )
}
