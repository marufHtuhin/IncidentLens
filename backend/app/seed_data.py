"""Seed data for IncidentLens.

Everything here is SIMULATED demo data: synthetic logs, traces, deploy
events and metrics for three demo services. It is labelled simulated in
the UI and README. No real production telemetry is involved.
"""

# ---------------------------------------------------------------------------
# Knowledge base: runbooks + postmortems (chunked and embedded into Chroma)
# ---------------------------------------------------------------------------

KB_DOCS = [
    {
        "doc_id": "RB-01",
        "kind": "runbook",
        "service": "all",
        "title": "Runbook: Deploy-caused outage — rollback procedure",
        "text": (
            "When error rate or latency spikes within 15 minutes of a deploy, "
            "treat the deploy as the prime suspect. Check: (1) deploy timestamp "
            "vs error onset — a gap under 15 minutes is strong evidence; "
            "(2) whether the previous version was stable for days; (3) whether "
            "the errors are new error classes introduced by the new version "
            "(new exception types, new endpoints failing). If the deploy is the "
            "likely cause, the standard remediation is a ROLLBACK to the previous "
            "known-good version, followed by verification that the error rate "
            "returns to baseline. Never roll forward a hotfix under incident "
            "pressure without a canary. Rollback requires human approval."
        ),
    },
    {
        "doc_id": "RB-02",
        "kind": "runbook",
        "service": "all",
        "title": "Runbook: Database connection pool exhaustion",
        "text": (
            "Symptoms of connection pool exhaustion: API latency rises sharply "
            "(p99 in seconds), requests queue waiting for a connection, pool "
            "utilization at or near 100%, active connections pegged at the pool "
            "max, while database CPU stays normal and there is no recent deploy. "
            "Common causes: a traffic ramp, a slow query holding connections, "
            "or a connection leak after a code change. Immediate mitigations: "
            "increase pool size, set a statement timeout, kill long-running "
            "queries, or shed load. Fix the leaking/slow query afterwards. "
            "Pool changes require human approval."
        ),
    },
    {
        "doc_id": "RB-03",
        "kind": "runbook",
        "service": "all",
        "title": "Runbook: False alarm / transient error triage",
        "text": (
            "Not every alert is a real incident. A spike that self-recovers "
            "within minutes, with no deploy, no saturation and no sustained "
            "error rate, is usually a transient upstream blip or a brief "
            "network flap. Confirm: error rate returned to baseline on its own, "
            "no intervention was applied, and no resource is saturated. If all "
            "three hold, the correct outcome is NO ACTION NEEDED — log it, "
            "keep monitoring, and consider tuning the alert threshold so the "
            "same blip does not page again. Do not restart or roll back a "
            "healthy service."
        ),
    },
    {
        "doc_id": "RB-04",
        "kind": "runbook",
        "service": "all",
        "title": "Runbook: High API latency investigation",
        "text": (
            "For high latency, separate the layers: check downstream dependency "
            "latency, database query latency, and connection pool wait time. "
            "If pool wait time dominates, see RB-02. If a single downstream "
            "dependency is slow, the fault is usually there. If latency rose "
            "exactly at a deploy, see RB-01. Always compare against the 7-day "
            "baseline before concluding."
        ),
    },
    {
        "doc_id": "PM-2026-11-04",
        "kind": "postmortem",
        "service": "checkout-api",
        "title": "Postmortem: checkout-api outage after v2.14.0 deploy (2026-11-04)",
        "text": (
            "On 2026-11-04, checkout-api v2.14.0 was deployed at 14:02. Within "
            "3 minutes the 5xx rate rose from 0.1% to 31%. Root cause: a new "
            "payment-validation code path threw an unhandled exception for "
            "orders with a null discount code. The previous version had been "
            "stable for 12 days. Remediation was a rollback to v2.13.9 at "
            "14:31; error rate returned to baseline within 4 minutes. Lesson: "
            "error onset within minutes of a deploy is the strongest single "
            "signal of a deploy regression."
        ),
    },
    {
        "doc_id": "PM-2026-10-19",
        "kind": "postmortem",
        "service": "payments-api",
        "title": "Postmortem: payments-api pool exhaustion during sale (2026-10-19)",
        "text": (
            "During a flash sale on 2026-10-19, payments-api latency p99 rose "
            "to 9 seconds. The database connection pool (max 20) was 100% "
            "utilised with a growing wait queue, while database CPU stayed "
            "below 40% and no deploy had happened in 48 hours. Root cause: a "
            "slow reporting query held connections for up to 40 seconds each "
            "under the traffic ramp. Remediation: pool raised 20 to 50, a "
            "30-second statement timeout added, and the reporting query moved "
            "to a read replica. Lesson: pool at 100% with normal DB CPU and "
            "no recent deploy points at pool exhaustion, not at the database."
        ),
    },
    {
        "doc_id": "PM-2026-09-27",
        "kind": "postmortem",
        "service": "search-api",
        "title": "Postmortem: search-api transient alert, no action (2026-09-27)",
        "text": (
            "On 2026-09-27 search-api paged for a 5xx spike that lasted 4 "
            "minutes and then recovered on its own. No deploy, no saturation, "
            "no config change. Traces showed brief timeouts to an upstream "
            "suggestion service that recovered independently. Root cause: "
            "transient upstream blip. Outcome: no action needed; the alert "
            "threshold was later raised so a sub-5-minute blip pages only once. "
            "Lesson: a self-recovering spike with no correlated change is a "
            "false alarm, not an incident."
        ),
    },
]

# ---------------------------------------------------------------------------
# Simulated telemetry per demo scenario.
# Each event: {"t": minutes relative to alert (negative = before),
#              "type": "log"|"metric"|"deploy"|"trace"|"alert",
#              "source": ..., "message": ..., "value": optional}
# ---------------------------------------------------------------------------

SCENARIOS = {
    "deploy-outage": {
        "service": "checkout-api",
        "severity": "critical",
        "title": "checkout-api 5xx rate 38% after deploy v2.14.3",
        "alert": (
            "ALERT: checkout-api 5xx error rate 38% (threshold 5%) for 10 min. "
            "p99 latency 4.2s. Deploy v2.14.3 went out 12 minutes before onset."
        ),
        "events": [
            {"t": -2880, "type": "deploy", "source": "ci/cd",
             "message": "Deployed checkout-api v2.14.2 (previous version) — stable for 14 days"},
            {"t": -60, "type": "metric", "source": "monitoring",
             "message": "Baseline healthy: 5xx rate 0.2%, p99 latency 210ms", "value": 0.2},
            {"t": -12, "type": "deploy", "source": "ci/cd",
             "message": "Deployed checkout-api v2.14.3 (commit a1b2c3d) — payment validation refactor"},
            {"t": -10, "type": "log", "source": "checkout-api",
             "message": "ERROR NullDiscountException: discount_code is None — new exception class, never seen before on v2.14.2"},
            {"t": -9, "type": "metric", "source": "monitoring",
             "message": "5xx rate climbing: 0.2% -> 12% -> 31% within 3 minutes of deploy", "value": 31.0},
            {"t": -5, "type": "trace", "source": "tracing",
             "message": "Trace sample: 87% of 5xx responses originate in new validateDiscount() code path added in v2.14.3"},
            {"t": 0, "type": "alert", "source": "alertmanager",
             "message": "ALERT fired: 5xx rate 38% sustained 10 min, p99 latency 4.2s"},
            {"t": 0, "type": "metric", "source": "monitoring",
             "message": "DB pool 34% utilised, DB CPU 22% — database healthy; no saturation", "value": 34.0},
            {"t": 2, "type": "log", "source": "checkout-api",
             "message": "ERROR NullDiscountException count 4,812 in last 10 min, all on v2.14.3 pods"},
        ],
        "expected_root_cause": "deploy-regression",
        "expected_action": "rollback",
    },
    "pool-exhaustion": {
        "service": "payments-api",
        "severity": "high",
        "title": "payments-api p99 latency 8s — DB connection pool saturated",
        "alert": (
            "ALERT: payments-api p99 latency 8.1s (threshold 2s) for 15 min. "
            "DB connection pool 100% utilised, wait queue growing. No deploy in 24h."
        ),
        "events": [
            {"t": -1440, "type": "deploy", "source": "ci/cd",
             "message": "Last deploy payments-api v1.9.1 was 24 hours ago — no recent change"},
            {"t": -45, "type": "metric", "source": "monitoring",
             "message": "Traffic ramp begins: requests/min 1,200 -> 3,400 (flash sale)", "value": 3400.0},
            {"t": -30, "type": "metric", "source": "monitoring",
             "message": "DB connection pool utilisation 62% -> 91% -> 100% (max 20 connections)", "value": 100.0},
            {"t": -25, "type": "log", "source": "payments-api",
             "message": "WARN ConnectionWaitTimeout: requests waiting >5s for a DB connection; wait queue length 180 and growing"},
            {"t": -20, "type": "trace", "source": "tracing",
             "message": "Trace sample: 92% of request time spent waiting for a DB connection (pool wait), query execution itself 40ms"},
            {"t": -15, "type": "metric", "source": "monitoring",
             "message": "DB CPU 38% (normal), DB query latency p99 40ms (normal) — database itself is healthy", "value": 38.0},
            {"t": -10, "type": "log", "source": "payments-api",
             "message": "WARN slow query: monthly_report query holding connections up to 40s each"},
            {"t": 0, "type": "alert", "source": "alertmanager",
             "message": "ALERT fired: p99 latency 8.1s sustained 15 min, pool 100% utilised"},
            {"t": 3, "type": "metric", "source": "monitoring",
             "message": "p99 latency still 7.8s; pool still 100%; errors are timeouts, not 5xx from app code", "value": 7.8},
        ],
        "expected_root_cause": "pool-exhaustion",
        "expected_action": "increase-pool",
    },
    "false-alarm": {
        "service": "search-api",
        "severity": "medium",
        "title": "search-api brief 5xx spike — self-recovered",
        "alert": (
            "ALERT: search-api 5xx rate 12% (threshold 5%) for 4 min, then "
            "recovered to 0.3% on its own with no intervention."
        ),
        "events": [
            {"t": -10080, "type": "deploy", "source": "ci/cd",
             "message": "Last deploy search-api v3.2.0 was 7 days ago — no recent change"},
            {"t": -30, "type": "metric", "source": "monitoring",
             "message": "Baseline healthy: 5xx rate 0.2%, p99 latency 180ms", "value": 0.2},
            {"t": -4, "type": "metric", "source": "monitoring",
             "message": "5xx rate spiked to 12% for 4 minutes", "value": 12.0},
            {"t": -4, "type": "trace", "source": "tracing",
             "message": "Trace sample: failing requests timed out calling upstream suggestion service (2s timeout), search-api code itself returned no errors"},
            {"t": -3, "type": "log", "source": "search-api",
             "message": "WARN UpstreamTimeout: suggestion service timeout after 2000ms (transient)"},
            {"t": 0, "type": "alert", "source": "alertmanager",
             "message": "ALERT fired at spike peak (5xx 12%)"},
            {"t": 1, "type": "metric", "source": "monitoring",
             "message": "5xx rate back to 0.3% on its own — self-recovered, no intervention applied", "value": 0.3},
            {"t": 2, "type": "metric", "source": "monitoring",
             "message": "DB pool 41% utilised, DB CPU 25%, p99 latency back to 190ms — all resources normal", "value": 41.0},
            {"t": 5, "type": "log", "source": "search-api",
             "message": "Upstream suggestion service healthy again; zero errors in last 5 min"},
        ],
        "expected_root_cause": "transient-upstream",
        "expected_action": "no-action",
    },
}

# What the seeded demo incidents look like in the API (created by /seed).
DEMO_INCIDENTS = [
    {
        "scenario_key": "deploy-outage",
        "title": SCENARIOS["deploy-outage"]["title"],
        "service": "checkout-api",
        "severity": "critical",
        "alert": SCENARIOS["deploy-outage"]["alert"],
    },
    {
        "scenario_key": "pool-exhaustion",
        "title": SCENARIOS["pool-exhaustion"]["title"],
        "service": "payments-api",
        "severity": "high",
        "alert": SCENARIOS["pool-exhaustion"]["alert"],
    },
    {
        "scenario_key": "false-alarm",
        "title": SCENARIOS["false-alarm"]["title"],
        "service": "search-api",
        "severity": "medium",
        "alert": SCENARIOS["false-alarm"]["alert"],
    },
]
