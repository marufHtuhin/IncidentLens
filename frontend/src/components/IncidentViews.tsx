import type { AuditEvent, Hypothesis, Incident, TimelineEvent } from '../api'

function fmtOffset(t: number): string {
  if (t === 0) return 'alert time'
  const abs = Math.abs(t)
  const label = abs >= 60 ? `${Math.floor(abs / 60)}h ${abs % 60}m` : `${abs}m`
  return t < 0 ? `T-${label}` : `T+${label}`
}

const TYPE_COLOR: Record<string, string> = {
  alert: '#dc2626',
  deploy: '#64748b',
  log: '#d97706',
  metric: '#2563eb',
  trace: '#0d9488',
}

export function TimelineView({ events }: { events: TimelineEvent[] }) {
  return (
    <div className="timeline">
      {events.map((e, i) => (
        <div key={i} className="tl-row">
          <span className="tl-time">{fmtOffset(e.t)}</span>
          <span
            className="tl-dot"
            style={{ background: TYPE_COLOR[e.type] ?? '#888' }}
          />
          <div className="tl-body">
            <span className="tl-type">{e.type}</span>
            <span className="tl-source">{e.source}</span>
            <p>{e.message}</p>
          </div>
        </div>
      ))}
    </div>
  )
}

export function HypothesisCard({ h, rank }: { h: Hypothesis; rank: number }) {
  const pct = Math.round(h.confidence * 100)
  return (
    <div className={`hyp-card ${rank === 0 ? 'top' : ''}`}>
      <div className="hyp-head">
        <span className="hyp-rank">#{rank + 1}</span>
        <h4>{h.title}</h4>
        <span className="hyp-conf">{pct}%</span>
      </div>
      <div className="conf-bar">
        <div style={{ width: `${pct}%` }} />
      </div>
      <p className="hyp-expl">{h.explanation}</p>
      <details>
        <summary>Evidence ({h.evidence.length})</summary>
        <ul>
          {h.evidence.map((e, i) => (
            <li key={i}>
              <b>{fmtOffset(e.t)}</b> [{e.source}] {e.message}
            </li>
          ))}
        </ul>
      </details>
      {h.citations.length > 0 && (
        <div className="citations">
          <b>Sources:</b>{' '}
          {h.citations.map((c) => (
            <span key={c.doc_id} className="cite" title={c.title}>
              {c.doc_id} ({c.kind})
            </span>
          ))}
        </div>
      )}
      {h.counter_evidence.length > 0 && (
        <details>
          <summary>Not confirmed ({h.counter_evidence.length})</summary>
          <ul>
            {h.counter_evidence.map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

export function AuditTrail({ audit }: { audit: AuditEvent[] }) {
  return (
    <ol className="audit">
      {audit.map((a, i) => (
        <li key={i}>
          <span className={`actor ${a.actor}`}>{a.actor}</span>
          <code>{a.action}</code>
          <span className="audit-detail">{a.detail}</span>
          <span className="audit-time">
            {new Date(a.created_at).toLocaleTimeString()}
          </span>
        </li>
      ))}
    </ol>
  )
}

export function SeverityBadge({ severity }: { severity: string }) {
  return <span className={`sev sev-${severity}`}>{severity}</span>
}

export function StatusBadge({ status }: { status: string }) {
  return <span className={`status status-${status}`}>{status.replace(/_/g, ' ')}</span>
}

export type { Incident }
