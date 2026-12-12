import { useEffect, useState } from 'react'
import { api, formatApiError, type Monitor } from '../api'
import { EmptyState, fmtDateTime, fmtTimeAgo } from '../components/Layout'
import { MonitorStatus } from './Monitors'

export default function MonitorDetail({
  monitorId,
  onBack,
  onChanged,
  onOpenIncident,
}: {
  monitorId: string
  onBack: () => void
  onChanged: () => void
  onOpenIncident: (id: string) => void
}) {
  const [mon, setMon] = useState<Monitor | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [intervalSeconds, setIntervalSeconds] = useState(60)
  const [failureThreshold, setFailureThreshold] = useState(2)
  const [incidentOpened, setIncidentOpened] = useState<string | null>(null)

  const load = async () => {
    try {
      const m = await api.getMonitor(monitorId)
      setMon(m)
      setName(m.name)
      setUrl(m.url)
      setIntervalSeconds(m.interval_seconds)
      setFailureThreshold(m.failure_threshold)
    } catch (e) {
      setError(formatApiError(e))
    }
  }

  useEffect(() => {
    setMon(null)
    setError('')
    setNotice('')
    setEditing(false)
    setConfirmDelete(false)
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [monitorId])

  const checkNow = async () => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.checkMonitorNow(monitorId)
      setMon(res.monitor)
      onChanged()
      if (res.incident) {
        setNotice(`Check failed — incident opened for this monitor.`)
        setIncidentOpened(res.incident.id)
      } else {
        setNotice(
          res.check.ok
            ? `Check OK — HTTP ${res.check.status_code}, ${Math.round(res.check.latency_ms ?? 0)} ms.`
            : `Check failed — ${res.check.error ?? `HTTP ${res.check.status_code}`}.`,
        )
      }
      await load()
    } catch (e) {
      setError(formatApiError(e))
    } finally {
      setBusy(false)
    }
  }

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const updated = await api.updateMonitor(monitorId, {
        name,
        url,
        interval_seconds: intervalSeconds,
        failure_threshold: failureThreshold,
      })
      setMon(updated)
      setEditing(false)
      onChanged()
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setBusy(false)
    }
  }

  const toggleActive = async () => {
    if (!mon) return
    setBusy(true)
    setError('')
    try {
      const updated = await api.updateMonitor(monitorId, { is_active: !mon.is_active })
      setMon(updated)
      onChanged()
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    setBusy(true)
    try {
      await api.deleteMonitor(monitorId)
      onChanged()
      onBack()
    } catch (err) {
      setError(formatApiError(err))
    } finally {
      setBusy(false)
    }
  }

  if (error && !mon) {
    return (
      <div className="stack">
        <button className="ghost sm" onClick={onBack} style={{ alignSelf: 'flex-start' }}>
          ← All monitors
        </button>
        <div className="alert error">{error}</div>
      </div>
    )
  }
  if (!mon) return <p className="muted">Loading monitor…</p>

  const checks = mon.checks ?? []

  return (
    <div className="stack">
      <div>
        <button className="ghost sm" onClick={onBack}>
          ← All monitors
        </button>
      </div>

      {error && <div className="alert error">{error}</div>}
      {notice && (
        <div className="alert info">
          {notice}{' '}
          {incidentOpened && (
            <button className="ghost sm" onClick={() => onOpenIncident(incidentOpened)}>
              View incident →
            </button>
          )}
        </div>
      )}

      <div className="card">
        <div className="card-body">
          <div className="detail-head">
            <div>
              <h2>{mon.name}</h2>
              <p className="muted small mono">{mon.url}</p>
            </div>
            <MonitorStatus m={mon} />
          </div>

          <dl className="kv mt-16">
            <dt>Last latency</dt>
            <dd>{mon.last_latency_ms != null ? `${Math.round(mon.last_latency_ms)} ms` : '—'}</dd>
            <dt>Last checked</dt>
            <dd>{fmtDateTime(mon.last_checked_at)}</dd>
            <dt>Consecutive failures</dt>
            <dd>
              {mon.consecutive_failures} (incident opens at {mon.failure_threshold})
            </dd>
            <dt>Check interval</dt>
            <dd>every {mon.interval_seconds}s</dd>
            <dt>Created</dt>
            <dd>{fmtDateTime(mon.created_at)}</dd>
          </dl>

          <div className="row mt-16">
            <button className="primary" onClick={checkNow} disabled={busy}>
              {busy ? 'Checking…' : 'Check now'}
            </button>
            <button onClick={() => setEditing((v) => !v)} disabled={busy}>
              {editing ? 'Cancel edit' : 'Edit'}
            </button>
            <button onClick={toggleActive} disabled={busy}>
              {mon.is_active ? 'Pause' : 'Resume'}
            </button>
            <span className="spacer" />
            {!confirmDelete ? (
              <button className="danger" onClick={() => setConfirmDelete(true)} disabled={busy}>
                Delete
              </button>
            ) : (
              <span className="row">
                <span className="small">Delete this monitor?</span>
                <button className="danger sm" onClick={remove} disabled={busy}>
                  Yes, delete
                </button>
                <button className="sm" onClick={() => setConfirmDelete(false)}>
                  Keep it
                </button>
              </span>
            )}
          </div>

          {editing && (
            <form onSubmit={save} className="mt-16">
              <div className="field">
                <label htmlFor="md-name">Name</label>
                <input id="md-name" value={name} onChange={(e) => setName(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="md-url">URL</label>
                <input id="md-url" type="url" value={url} onChange={(e) => setUrl(e.target.value)} required minLength={8} />
              </div>
              <div className="field">
                <label htmlFor="md-interval">Check interval (seconds, min 10)</label>
                <input
                  id="md-interval"
                  type="number"
                  min={10}
                  value={intervalSeconds}
                  onChange={(e) => setIntervalSeconds(Number(e.target.value))}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="md-threshold">Failures in a row before an incident opens (min 1)</label>
                <input
                  id="md-threshold"
                  type="number"
                  min={1}
                  value={failureThreshold}
                  onChange={(e) => setFailureThreshold(Number(e.target.value))}
                  required
                />
              </div>
              <button type="submit" className="primary" disabled={busy}>
                {busy ? 'Saving…' : 'Save changes'}
              </button>
            </form>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <h3>Recent checks</h3>
          <span className="muted">Last {checks.length} of 20</span>
        </div>
        <div className="card-body flush">
          {checks.length === 0 ? (
            <EmptyState
              title="No checks yet"
              body="Run “Check now” or wait for the next scheduled interval."
              action={
                <button className="primary sm" onClick={checkNow} disabled={busy}>
                  Check now
                </button>
              }
            />
          ) : (
            <div className="table-wrap">
              <table className="data">
                <thead>
                  <tr>
                    <th>Result</th>
                    <th className="num">HTTP</th>
                    <th className="num">Latency</th>
                    <th>Checked at</th>
                    <th>Error</th>
                  </tr>
                </thead>
                <tbody>
                  {checks.map((c) => (
                    <tr key={c.id}>
                      <td>
                        {c.ok ? (
                          <span className="badge badge-green">
                            <span className="dot" /> OK
                          </span>
                        ) : (
                          <span className="badge badge-red">
                            <span className="dot" /> Failed
                          </span>
                        )}
                      </td>
                      <td className="num">{c.status_code ?? '—'}</td>
                      <td className="num">
                        {c.latency_ms != null ? `${Math.round(c.latency_ms)} ms` : '—'}
                      </td>
                      <td className="muted-cell">{fmtTimeAgo(c.checked_at)}</td>
                      <td className="muted-cell">{c.error ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
