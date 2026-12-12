import { useEffect, useState } from 'react'
import { api, formatApiError, type Incident } from '../api'
import {
  AuditTrail,
  HypothesisCard,
  SeverityBadge,
  StatusBadge,
  TimelineView,
} from '../components/IncidentViews'
import { fmtDateTime } from '../components/Layout'

export default function IncidentDetail({
  incidentId,
  userName,
  onBack,
  onChanged,
}: {
  incidentId: string
  userName: string
  onBack: () => void
  onChanged: () => void
}) {
  const [selected, setSelected] = useState<Incident | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reason, setReason] = useState('')

  useEffect(() => {
    let cancelled = false
    setSelected(null)
    setError('')
    api
      .getIncident(incidentId)
      .then((inc) => {
        if (!cancelled) setSelected(inc)
      })
      .catch((e) => {
        if (!cancelled) setError(formatApiError(e))
      })
    return () => {
      cancelled = true
    }
  }, [incidentId])

  const run = async (fn: () => Promise<Incident>, label: string) => {
    setBusy(true)
    setError('')
    try {
      const updated = await fn()
      setSelected(updated)
      onChanged()
    } catch (e) {
      setError(`${label} failed: ${formatApiError(e)}`)
    } finally {
      setBusy(false)
    }
  }

  if (error && !selected) {
    return (
      <div className="stack">
        <button className="ghost sm" onClick={onBack} style={{ alignSelf: 'flex-start' }}>
          ← All incidents
        </button>
        <div className="alert error">{error}</div>
      </div>
    )
  }

  if (!selected) return <p className="muted">Loading incident…</p>

  const inv = selected.investigation
  const rec = selected.recommendation

  return (
    <div className="stack">
      <div>
        <button className="ghost sm" onClick={onBack}>
          ← All incidents
        </button>
      </div>

      {error && <div className="alert error">{error}</div>}

      <div className="card">
        <div className="card-body">
          <div className="detail-head">
            <div>
              <h2>{selected.title}</h2>
              <p className="muted small">
                {selected.id} · {selected.service} · {fmtDateTime(selected.created_at)}
              </p>
            </div>
            <div className="row">
              <SeverityBadge severity={selected.severity} />
              <StatusBadge status={selected.status} />
            </div>
          </div>
          <p className="alert-text mt-16">{selected.alert}</p>

          <div className="row mt-16">
            <button
              className="primary"
              disabled={busy || selected.status === 'investigating'}
              onClick={() => run(() => api.investigate(selected.id), 'Investigate')}
            >
              {busy ? 'Working…' : selected.investigation ? 'Re-investigate' : 'Investigate'}
            </button>
            <span className="muted small">
              The agent investigates and recommends only — it never applies a fix. Every action
              needs your approval. Each investigation counts toward your monthly quota.
            </span>
          </div>
        </div>
      </div>

      {inv?.rca && (
        <div className="rca">
          <h3>Root cause analysis</h3>
          {inv.rca.needs_human_review && (
            <p className="warn-box">Low confidence — human review required.</p>
          )}
          <p>
            <b>{inv.rca.title}</b> — {Math.round(inv.rca.confidence * 100)}% confidence
          </p>
          <p className="mt-8">{inv.rca.summary}</p>
          <p className="muted small mt-8">
            Analysis mode: {inv.llm_mode}
          </p>
        </div>
      )}

      {rec && (
        <div className="rec">
          <h3>Recommended action</h3>
          <p>
            <b>{rec.title}</b> ({rec.type})
          </p>
          <p className="mt-8">{rec.detail}</p>
          <p className="muted mt-8">Risk: {rec.risk}</p>
          <p className="mt-8">
            Status: <b>{rec.status.replace(/_/g, ' ')}</b>
            {rec.approved_by && ` · by ${rec.approved_by}`}
          </p>
          {rec.status === 'awaiting_approval' && (
            <div className="decision">
              <input
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Reason (optional)"
              />
              <button
                className="approve"
                disabled={busy}
                onClick={() => run(() => api.approve(selected.id, reason, userName), 'Approve')}
              >
                Approve
              </button>
              <button
                className="danger"
                disabled={busy}
                onClick={() => run(() => api.reject(selected.id, reason, userName), 'Reject')}
              >
                Reject
              </button>
              <span className="muted small">
                Approval records your decision only — the action is NOT applied by the agent.
              </span>
            </div>
          )}
        </div>
      )}

      {inv && inv.hypotheses.length > 0 && (
        <div>
          <h3 className="section-title">Hypotheses (confidence-ranked)</h3>
          {inv.hypotheses.map((h, i) => (
            <HypothesisCard key={h.id} h={h} rank={i} />
          ))}
        </div>
      )}

      {inv && (
        <div className="card">
          <div className="card-head">
            <h3>Timeline</h3>
            <span className="muted">Logs · metrics · deploys · traces</span>
          </div>
          <div className="card-body">
            <TimelineView events={inv.timeline} />
          </div>
        </div>
      )}

      {selected.audit && selected.audit.length > 0 && (
        <div className="card">
          <div className="card-head">
            <h3>Audit trail</h3>
            <span className="muted">Every agent and human action, recorded</span>
          </div>
          <div className="card-body">
            <AuditTrail audit={selected.audit} />
          </div>
        </div>
      )}
    </div>
  )
}
