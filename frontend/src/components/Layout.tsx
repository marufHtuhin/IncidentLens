import type { ReactNode } from 'react'
import type { Org, User } from '../api'

export type Page =
  | 'overview'
  | 'incidents'
  | 'incident'
  | 'monitors'
  | 'monitor'
  | 'billing'
  | 'settings'

export const PAGE_TITLES: Record<Page, string> = {
  overview: 'Overview',
  incidents: 'Incidents',
  incident: 'Incident detail',
  monitors: 'Monitors',
  monitor: 'Monitor detail',
  billing: 'Billing',
  settings: 'Settings',
}

const NAV: { page: Page; label: string; icon: string }[] = [
  { page: 'overview', label: 'Overview', icon: '▦' },
  { page: 'incidents', label: 'Incidents', icon: '!' },
  { page: 'monitors', label: 'Monitors', icon: '◉' },
  { page: 'billing', label: 'Billing', icon: '$' },
  { page: 'settings', label: 'Settings', icon: '⚙' },
]

export function Sidebar({
  user,
  orgs,
  activeOrg,
  page,
  openIncidents,
  onNavigate,
  onSwitchOrg,
  onLogout,
}: {
  user: User
  orgs: Org[]
  activeOrg: Org
  page: Page
  openIncidents: number
  onNavigate: (p: Page) => void
  onSwitchOrg: (orgId: string) => void
  onLogout: () => void
}) {
  const initials = (user.name || user.email || '?')
    .split(' ')
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark">I</span>
        <div>
          <div className="brand-name">IncidentLens</div>
          <div className="brand-sub">SRE incident investigation</div>
        </div>
      </div>

      <div className="org-switcher">
        <label htmlFor="org-select">Organization</label>
        <select
          id="org-select"
          value={activeOrg.id}
          onChange={(e) => onSwitchOrg(e.target.value)}
        >
          {orgs.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
        <div className="org-role">Your role: {activeOrg.role}</div>
      </div>

      <nav className="nav">
        <div className="nav-label">Monitor</div>
        {NAV.map((item) => (
          <button
            key={item.page}
            className={`nav-item ${
              page === item.page ||
              (item.page === 'incidents' && page === 'incident') ||
              (item.page === 'monitors' && page === 'monitor')
                ? 'active'
                : ''
            }`}
            onClick={() => onNavigate(item.page)}
          >
            <span className="nav-icon">{item.icon}</span>
            {item.label}
            {item.page === 'incidents' && openIncidents > 0 && (
              <span className="nav-count">{openIncidents}</span>
            )}
          </button>
        ))}
      </nav>

      <div className="sidebar-foot">
        <button className="user-chip" onClick={() => onNavigate('settings')} title="Settings">
          <span className="avatar">{initials}</span>
          <span className="user-meta">
            <span className="user-name">{user.name}</span>
            <span className="user-email">{user.email}</span>
          </span>
        </button>
        <button className="ghost sm" onClick={onLogout} style={{ marginTop: 4 }}>
          Sign out
        </button>
      </div>
    </aside>
  )
}

export function Topbar({
  title,
  llmMode,
  dark,
  onToggleDark,
  children,
}: {
  title: string
  llmMode: string
  dark: boolean
  onToggleDark: () => void
  children?: ReactNode
}) {
  return (
    <div className="topbar">
      <h1>{title}</h1>
      <div className="topbar-right">
        <span className="pill">
          <span className="dot" style={{ background: 'var(--green)' }} />
          LLM: {llmMode}
        </span>
        {children}
        <button className="ghost sm" onClick={onToggleDark} title="Toggle dark mode">
          {dark ? 'Light mode' : 'Dark mode'}
        </button>
      </div>
    </div>
  )
}

export function ErrorAlert({ message, onDismiss }: { message: string; onDismiss?: () => void }) {
  if (!message) return null
  return (
    <div className="alert error" role="alert">
      {message}
      {onDismiss && (
        <button className="ghost sm" onClick={onDismiss} style={{ float: 'right' }}>
          Dismiss
        </button>
      )}
    </div>
  )
}

export function Notice({ kind, children }: { kind: 'info' | 'success' | 'warn'; children: ReactNode }) {
  return <div className={`alert ${kind}`}>{children}</div>
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="empty">
      <b>{title}</b>
      {body && <div>{body}</div>}
      {action && <div style={{ marginTop: 12 }}>{action}</div>}
    </div>
  )
}

export function Modal({
  title,
  sub,
  onClose,
  children,
}: {
  title: string
  sub?: string
  onClose: () => void
  children: ReactNode
}) {
  return (
    <div
      className="modal-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="modal" role="dialog" aria-label={title}>
        <h2>{title}</h2>
        {sub && <p className="sub">{sub}</p>}
        {children}
      </div>
    </div>
  )
}

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString()
}

export function fmtTimeAgo(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const secs = Math.floor((Date.now() - d.getTime()) / 1000)
  if (secs < 60) return 'just now'
  if (secs < 3600) return `${Math.floor(secs / 60)}m ago`
  if (secs < 86400) return `${Math.floor(secs / 3600)}h ago`
  return `${Math.floor(secs / 86400)}d ago`
}
