import { useEffect, useState } from 'react'
import { api, formatApiError, type BillingStatus } from '../api'

function UsageBar({
  label,
  used,
  limit,
  unit,
}: {
  label: string
  used: number
  limit: number | null
  unit: string
}) {
  const pct = limit === null ? 0 : Math.min(100, Math.round((used / Math.max(limit, 1)) * 100))
  const cls = limit !== null && used >= limit ? 'full' : pct >= 80 ? 'warn' : ''
  return (
    <div className="usage-row">
      <div className="usage-label">
        <span>{label}</span>
        <span>
          <b>{used}</b> {limit === null ? `of unlimited ${unit}` : `/ ${limit} ${unit}`}
        </span>
      </div>
      {limit === null ? (
        <div className="bar">
          <div style={{ width: '100%', background: 'var(--green)' }} />
        </div>
      ) : (
        <div className="bar">
          <div className={cls} style={{ width: `${pct}%` }} />
        </div>
      )}
    </div>
  )
}

export default function BillingPage({ billing }: { billing: BillingStatus | null }) {
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    if (params.get('session_id')) {
      setNotice(
        'Checkout completed. Your plan upgrades once Stripe confirms the subscription (webhook). Refresh this page in a moment to see the new plan.',
      )
      window.history.replaceState({}, '', window.location.pathname)
    }
  }, [])

  const upgrade = async () => {
    setBusy(true)
    setError('')
    try {
      const origin = window.location.origin
      const res = await api.checkout(
        `${origin}/billing?session_id={CHECKOUT_SESSION_ID}`,
        `${origin}/billing`,
      )
      window.open(res.checkout_url, '_blank', 'noopener')
    } catch (e) {
      const err = e as { status?: number; message: string }
      if (err.status === 503) {
        setError(
          'Billing is not configured in this environment — Stripe test keys are not set, so checkout is unavailable. No charge was made.',
        )
      } else {
        setError(formatApiError(e))
      }
    } finally {
      setBusy(false)
    }
  }

  if (!billing) return <p className="muted">Loading billing…</p>

  const isPro = billing.plan === 'pro'
  const inv = billing.usage

  return (
    <div className="stack">
      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      <div className="card">
        <div className="card-head">
          <h3>Current plan</h3>
          <span className={`badge ${isPro ? 'badge-blue' : 'badge-grey'}`}>
            {isPro ? 'Pro' : 'Free'}
          </span>
        </div>
        <div className="card-body">
          <p>
            {isPro
              ? 'Pro plan — unlimited monitors and 100 investigations per month.'
              : 'Free plan — up to 3 monitors and 10 investigations per month.'}
          </p>
          <p className="muted small mt-8">
            Billing period: {billing.month} · Stripe{' '}
            {billing.stripe_configured ? 'configured (test mode)' : 'not configured'}
          </p>
          <div className="mt-16">
            <UsageBar
              label="Investigations this month"
              used={inv.investigations_used}
              limit={inv.investigations_limit}
              unit="investigations"
            />
            <UsageBar
              label="Monitors"
              used={inv.monitors_used}
              limit={inv.monitors_limit}
              unit="monitors"
            />
          </div>
          {!isPro && (
            <div className="row mt-16">
              <button className="primary" onClick={upgrade} disabled={busy}>
                {busy ? 'Working…' : 'Upgrade to Pro'}
              </button>
              <span className="muted small">
                {billing.stripe_configured
                  ? 'Opens Stripe Checkout (test mode). No real charge in test mode.'
                  : 'Checkout is unavailable until Stripe test keys are configured — see the note below.'}
              </span>
            </div>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h3>Free</h3>
            <span className="badge badge-grey">$0</span>
          </div>
          <div className="card-body">
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              <li>3 monitors</li>
              <li>10 investigations / month</li>
              <li>Root cause analysis + approval gate</li>
              <li>Team members &amp; invites</li>
            </ul>
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <h3>Pro</h3>
            <span className="badge badge-blue">Upgrade</span>
          </div>
          <div className="card-body">
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              <li>Unlimited monitors</li>
              <li>100 investigations / month</li>
              <li>Everything in Free</li>
              <li>Priority investigation queue</li>
            </ul>
            {!isPro && (
              <button className="primary mt-16" onClick={upgrade} disabled={busy}>
                {busy ? 'Working…' : 'Upgrade to Pro'}
              </button>
            )}
          </div>
        </div>
      </div>

      {!billing.stripe_configured && (
        <div className="alert warn">
          <b>Billing not configured in this environment.</b> The backend has no Stripe test
          keys set, so the Upgrade button cannot open a checkout. This is an environment
          setting, not a product error — set STRIPE_SECRET_KEY and STRIPE_PRICE_ID on the
          backend (test mode only) to enable it.
        </div>
      )}
    </div>
  )
}
