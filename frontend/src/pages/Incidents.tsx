import { useState } from 'react'
import { api, formatApiError, type Incident } from '../api'
import { SeverityBadge, StatusBadge } from '../components/IncidentViews'
import { EmptyState, Modal, fmtTimeAgo } from '../components/Layout'

const SEVERITIES = ['low', 'medium', 'high', 'critical'] as const

export default function IncidentsPage({
  incidents,
  onOpenIncident,
  onRefresh,
}: {
  incidents: Incident[]
  onOpenIncident: (id: string) => void
  onRefresh: () => void
}) {
  const [statusFilter, setStatusFilter] = useState('all')
  const [showCreate, setShowCreate] = useState(false)
  const [title, setTitle] = useState('')
  const [service, setService] = useState('')
  const [severity, setSeverity] = useState<string>('medium')
  const [alert, setAlert] = useState('')
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState('')

  const filtered =
    statusFilter === 'all'
      ? incidents
      : statusFilter === 'open'
        ? incidents.filter((i) => i.status === 'open' || i.status === 'investigating')
        : incidents.filter((i) => i.status === statusFilter)

  const create = async (e: React.FormEvent) => {
    e.preventDefault()
    setCreating(true)
    setError('')
    try {
      const created = await api.createIncident({ title, service, severity, alert })
      setShowCreate(false)
      setTitle('')
      setService('')
      setSeverity('medium')
      setAlert('')
      onRefresh()
      onOpenIncident(created.id)
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setCreating(false)
    }
  }

  return (
    <div className="stack">
      <div className="toolbar">
        <select
          className="filter-select"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
        >
          <option value="all">All statuses</option>
          <option value="open">Open</option>
          <option value="investigating">Investigating</option>
          <option value="investigated">Investigated</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </select>
        <span className="muted small">
          {filtered.length} of {incidents.length} incidents
        </span>
        <span className="spacer" />
        <button className="primary" onClick={() => setShowCreate(true)}>
          New incident
        </button>
      </div>

      <div className="card">
        <div className="card-body flush">
          {filtered.length === 0 ? (
            <EmptyState
              title={incidents.length === 0 ? 'No incidents yet' : 'No incidents match this filter'}
              body={
                incidents.length === 0
                  ? 'Add a monitor to detect failures automatically, or create an incident manually.'
                  : 'Try a different status filter.'
              }
              action={
                incidents.length === 0 ? (
                  <button className="primary sm" onClick={() => setShowCreate(true)}>
                    New incident
                  </button>
                ) : undefined
              }
            />
          ) : (
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>Incident</th>
                    <th>Service</th>
                    <th>Severity</th>
                    <th>Status</th>
                    <th>Opened</th>
                    <th>Investigation</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((i) => (
                    <tr key={i.id} className="clickable" onClick={() => onOpenIncident(i.id)}>
                      <td>
                        <div className="cell-title">{i.title}</div>
                        <div className="cell-sub mono">{i.id}</div>
                      </td>
                      <td>{i.service}</td>
                      <td><SeverityBadge severity={i.severity} /></td>
                      <td><StatusBadge status={i.status} /></td>
                      <td className="muted-cell">{fmtTimeAgo(i.created_at)}</td>
                      <td className="muted-cell">
                        {i.investigation
                          ? i.investigation.rca
                            ? `${Math.round(i.investigation.rca.confidence * 100)}% confidence`
                            : 'Investigated'
                          : 'Not investigated'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <p className="muted small">
        The agent investigates and recommends only — it never applies a fix. Every
        recommendation needs human approval.
      </p>

      {showCreate && (
        <Modal title="New incident" sub="Open an incident manually. Run an investigation from its detail page." onClose={() => setShowCreate(false)}>
          {error && <div className="alert error">{error}</div>}
          <form onSubmit={create}>
            <div className="field">
              <label htmlFor="inc-title">Title</label>
              <input id="inc-title" value={title} onChange={(e) => setTitle(e.target.value)} required minLength={3} placeholder="checkout-api latency spike" />
            </div>
            <div className="field">
              <label htmlFor="inc-service">Service</label>
              <input id="inc-service" value={service} onChange={(e) => setService(e.target.value)} required placeholder="checkout-api" />
            </div>
            <div className="field">
              <label htmlFor="inc-severity">Severity</label>
              <select id="inc-severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
                {SEVERITIES.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="inc-alert">Alert</label>
              <textarea id="inc-alert" value={alert} onChange={(e) => setAlert(e.target.value)} required minLength={3} rows={3} placeholder="ALERT: p95 latency above 800ms for 5 minutes" />
            </div>
            <div className="modal-actions">
              <button type="button" onClick={() => setShowCreate(false)}>Cancel</button>
              <button type="submit" className="primary" disabled={creating}>
                {creating ? 'Creating…' : 'Create incident'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
