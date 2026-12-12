import type { BillingStatus, Incident, Monitor } from '../api'
import { SeverityBadge, StatusBadge } from '../components/IncidentViews'
import { EmptyState, fmtTimeAgo } from '../components/Layout'
import type { Page } from '../components/Layout'

export default function Overview({
  incidents,
  monitors,
  billing,
  onNavigate,
  onOpenIncident,
}: {
  incidents: Incident[]
  monitors: Monitor[]
  billing: BillingStatus | null
  onNavigate: (p: Page) => void
  onOpenIncident: (id: string) => void
}) {
  const up = monitors.filter((m) => m.last_status === 'up').length
  const down = monitors.filter((m) => m.last_status === 'down' || m.last_status === 'error').length
  const neverChecked = monitors.filter((m) => m.last_status === null && m.is_active).length
  const open = incidents.filter((i) => i.status === 'open' || i.status === 'investigating').length
  const investigated = incidents.filter((i) => i.status === 'investigated' || i.status === 'approved').length
  const invUsed = billing?.usage.investigations_used ?? 0
  const invLimit = billing?.usage.investigations_limit ?? 0

  const recent = [...incidents].slice(0, 6)

  return (
    <div className="stack">
      <div className="kpi-grid">
        <div className="card kpi">
          <div className="kpi-label">Monitors up</div>
          <div className="kpi-value">
            {up}
            <span className="small muted"> / {monitors.length}</span>
          </div>
          <div className="kpi-sub">
            {down > 0 ? (
              <b style={{ color: 'var(--red)' }}>{down} down</b>
            ) : neverChecked > 0 ? (
              `${neverChecked} never checked`
            ) : (
              'All monitors healthy'
            )}
          </div>
        </div>
        <div className="card kpi">
          <div className="kpi-label">Monitors down</div>
          <div className="kpi-value" style={down > 0 ? { color: 'var(--red)' } : undefined}>
            {down}
          </div>
          <div className="kpi-sub">
            {monitors.filter((m) => !m.is_active).length} paused
          </div>
        </div>
        <div className="card kpi">
          <div className="kpi-label">Open incidents</div>
          <div className="kpi-value">{open}</div>
          <div className="kpi-sub">
            <b>{investigated}</b> investigated · <b>{incidents.length}</b> total
          </div>
        </div>
        <div className="card kpi">
          <div className="kpi-label">Investigations · {billing?.month ?? 'this month'}</div>
          <div className="kpi-value">
            {invUsed}
            <span className="small muted"> / {invLimit}</span>
          </div>
          <div className="kpi-sub">
            Plan: <b>{billing?.plan ?? '—'}</b>
            {billing && invLimit - invUsed <= 2 && invLimit > 0 && (
              <> · <b style={{ color: 'var(--amber)' }}>quota nearly used</b></>
            )}
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h3>Recent incidents</h3>
            <button className="ghost sm" onClick={() => onNavigate('incidents')}>
              View all →
            </button>
          </div>
          <div className="card-body flush">
            {recent.length === 0 ? (
              <EmptyState
                title="No incidents yet"
                body="Add a monitor and IncidentLens opens an incident automatically when it goes down — or create an incident manually."
                action={
                  <button className="primary sm" onClick={() => onNavigate('monitors')}>
                    Add a monitor
                  </button>
                }
              />
            ) : (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Incident</th>
                      <th>Severity</th>
                      <th>Status</th>
                      <th>Opened</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recent.map((i) => (
                      <tr key={i.id} className="clickable" onClick={() => onOpenIncident(i.id)}>
                        <td>
                          <div className="cell-title">{i.title}</div>
                          <div className="cell-sub">{i.service}</div>
                        </td>
                        <td><SeverityBadge severity={i.severity} /></td>
                        <td><StatusBadge status={i.status} /></td>
                        <td className="muted-cell">{fmtTimeAgo(i.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <h3>Monitors</h3>
            <button className="ghost sm" onClick={() => onNavigate('monitors')}>
              View all →
            </button>
          </div>
          <div className="card-body flush">
            {monitors.length === 0 ? (
              <EmptyState
                title="No monitors yet"
                body="Add a URL to check and IncidentLens opens an incident when it goes down."
                action={
                  <button className="primary sm" onClick={() => onNavigate('monitors')}>
                    Add a monitor
                  </button>
                }
              />
            ) : (
              <div className="table-wrap">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Monitor</th>
                      <th>Status</th>
                      <th className="num">Latency</th>
                      <th>Last checked</th>
                    </tr>
                  </thead>
                  <tbody>
                    {monitors.slice(0, 6).map((m) => (
                      <tr key={m.id} className="clickable" onClick={() => onNavigate('monitors')}>
                        <td>
                          <div className="cell-title">{m.name}</div>
                          <div className="cell-sub mono">{m.url}</div>
                        </td>
                        <td>
                          {!m.is_active ? (
                            <span className="badge badge-grey">Paused</span>
                          ) : m.last_status === 'up' ? (
                            <span className="badge badge-green"><span className="dot" />Up</span>
                          ) : m.last_status === 'down' ? (
                            <span className="badge badge-red"><span className="dot" />Down</span>
                          ) : m.last_status === 'error' ? (
                            <span className="badge badge-amber"><span className="dot" />Error</span>
                          ) : (
                            <span className="badge badge-grey">Never checked</span>
                          )}
                        </td>
                        <td className="num">
                          {m.last_latency_ms != null ? `${Math.round(m.last_latency_ms)} ms` : '—'}
                        </td>
                        <td className="muted-cell">{fmtTimeAgo(m.last_checked_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>

    </div>
  )
}
