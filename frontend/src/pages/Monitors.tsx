import { useState } from 'react'
import { api, formatApiError, type Monitor } from '../api'
import { EmptyState, Modal, fmtTimeAgo } from '../components/Layout'

export function MonitorStatus({ m }: { m: Monitor }) {
  if (!m.is_active) return <span className="badge badge-grey">Paused</span>
  if (m.last_status === 'up')
    return (
      <span className="badge badge-green">
        <span className="dot" /> Up
      </span>
    )
  if (m.last_status === 'down')
    return (
      <span className="badge badge-red">
        <span className="dot" /> Down
      </span>
    )
  if (m.last_status === 'error')
    return (
      <span className="badge badge-amber">
        <span className="dot" /> Error
      </span>
    )
  return <span className="badge badge-grey">Never checked</span>
}

export default function MonitorsPage({
  monitors,
  onOpenMonitor,
  onRefresh,
}: {
  monitors: Monitor[]
  onOpenMonitor: (id: string) => void
  onRefresh: () => void
}) {
  const [showCreate, setShowCreate] = useState(false)
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [intervalSeconds, setIntervalSeconds] = useState(60)
  const [failureThreshold, setFailureThreshold] = useState(2)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const create = async (e: React.FormEvent) => {
    e.preventDefault()
    setCreating(true)
    setError('')
    try {
      const created = await api.createMonitor({
        name,
        url,
        interval_seconds: intervalSeconds,
        failure_threshold: failureThreshold,
      })
      setShowCreate(false)
      setName('')
      setUrl('')
      setIntervalSeconds(60)
      setFailureThreshold(2)
      onRefresh()
      onOpenMonitor(created.id)
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setCreating(false)
    }
  }

  const checkNow = async (id: string) => {
    setError('')
    setNotice('')
    try {
      const res = await api.checkMonitorNow(id)
      onRefresh()
      if (res.incident) {
        setNotice(
          `Check failed — incident ${res.incident.id} opened for this monitor. See Incidents.`,
        )
      } else {
        setNotice(
          res.check.ok
            ? `Check OK — HTTP ${res.check.status_code}, ${Math.round(res.check.latency_ms ?? 0)} ms.`
            : `Check failed — ${res.check.error ?? `HTTP ${res.check.status_code}`}.`,
        )
      }
    } catch (err) {
      setError(formatApiError(err))
    }
  }

  return (
    <div className="stack">
      <div className="toolbar">
        <span className="muted small">
          {monitors.length} monitor{monitors.length === 1 ? '' : 's'} · checked every
          interval you set · an incident opens automatically after the failure threshold
        </span>
        <span className="spacer" />
        <button className="primary" onClick={() => setShowCreate(true)}>
          Add monitor
        </button>
      </div>

      {error && !showCreate && <div className="alert error">{error}</div>}
      {notice && <div className="alert info">{notice}</div>}

      <div className="card">
        <div className="card-body flush">
          {monitors.length === 0 ? (
            <EmptyState
              title="No monitors yet"
              body="Add a URL to check. When it fails repeatedly, IncidentLens opens an incident and investigates it."
              action={
                <button className="primary sm" onClick={() => setShowCreate(true)}>
                  Add your first monitor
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
                    <th className="num">Failures</th>
                    <th>Last checked</th>
                    <th>Interval</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {monitors.map((m) => (
                    <tr key={m.id} className="clickable" onClick={() => onOpenMonitor(m.id)}>
                      <td>
                        <div className="cell-title">{m.name}</div>
                        <div className="cell-sub mono">{m.url}</div>
                      </td>
                      <td>
                        <MonitorStatus m={m} />
                      </td>
                      <td className="num">
                        {m.last_latency_ms != null ? `${Math.round(m.last_latency_ms)} ms` : '—'}
                      </td>
                      <td className="num">{m.consecutive_failures}</td>
                      <td className="muted-cell">{fmtTimeAgo(m.last_checked_at)}</td>
                      <td className="muted-cell">{m.interval_seconds}s</td>
                      <td>
                        <button
                          className="sm"
                          onClick={(e) => {
                            e.stopPropagation()
                            checkNow(m.id)
                          }}
                        >
                          Check now
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {showCreate && (
        <Modal
          title="Add monitor"
          sub="Free plan allows up to 3 monitors. Upgrade to Pro for unlimited."
          onClose={() => setShowCreate(false)}
        >
          {error && <div className="alert error">{error}</div>}
          <form onSubmit={create}>
            <div className="field">
              <label htmlFor="mon-name">Name</label>
              <input id="mon-name" value={name} onChange={(e) => setName(e.target.value)} required placeholder="Production homepage" />
            </div>
            <div className="field">
              <label htmlFor="mon-url">URL</label>
              <input id="mon-url" type="url" value={url} onChange={(e) => setUrl(e.target.value)} required minLength={8} placeholder="https://example.com/health" />
            </div>
            <div className="field">
              <label htmlFor="mon-interval">Check interval (seconds, min 10)</label>
              <input
                id="mon-interval"
                type="number"
                min={10}
                value={intervalSeconds}
                onChange={(e) => setIntervalSeconds(Number(e.target.value))}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="mon-threshold">Failures in a row before an incident opens (min 1)</label>
              <input
                id="mon-threshold"
                type="number"
                min={1}
                value={failureThreshold}
                onChange={(e) => setFailureThreshold(Number(e.target.value))}
                required
              />
            </div>
            <div className="modal-actions">
              <button type="button" onClick={() => setShowCreate(false)}>Cancel</button>
              <button type="submit" className="primary" disabled={creating}>
                {creating ? 'Adding…' : 'Add monitor'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  )
}
