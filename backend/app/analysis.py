"""Deterministic hypothesis engine.

Generates candidate root-cause hypotheses from the incident timeline and
scores them by checking explicit validation rules against timeline facts.
This is the core of the investigation and runs identically with or without
an LLM — the LLM only polishes wording (see llm.py).

Each hypothesis carries: id, title, explanation, confidence (0..1),
evidence (timeline events + KB citations that support it) and
counter_evidence (facts that argue against it). Confidence is the share
of its validation checks that passed, weighted by check importance.
"""

import re

# ---------------------------------------------------------------------------
# Hypothesis definitions: signals to look for in the timeline + how to score
# ---------------------------------------------------------------------------

HYPOTHESES = [
    {
        "id": "deploy-regression",
        "title": "Deploy regression — recent release introduced the fault",
        "signals": ["deploy"],
        "checks": [
            {
                "id": "deploy_before_onset",
                "weight": 3,
                "description": "A deploy happened within 15 min before error onset",
                "test": lambda ev: _deploy_within(ev, 15),
            },
            {
                "id": "new_error_class",
                "weight": 2,
                "description": "New error class/exception appeared that was never seen before",
                "test": lambda ev: _any(ev, r"new exception|never seen before|new .* code path"),
            },
            {
                "id": "prev_version_stable",
                "weight": 1,
                "description": "Previous version was stable for days before the deploy",
                "test": lambda ev: _any(ev, r"stable for \d+ days|previous version.*stable"),
            },
            {
                "id": "errors_on_new_version",
                "weight": 2,
                "description": "Errors occur only on pods running the new version",
                "test": lambda ev: _any(ev, r"new version|v\d+\.\d+\.\d+ pods"),
            },
        ],
        "action": {
            "type": "rollback",
            "title": "Roll back to the previous known-good version",
            "detail": "Roll back the service to the previous version and verify "
                      "the error rate returns to baseline within 5 minutes. "
                      "Do NOT roll forward a hotfix under incident pressure.",
            "risk": "Low — restores the last stable version; traffic impact limited to the rollback window.",
        },
    },
    {
        "id": "pool-exhaustion",
        "title": "Database connection pool exhaustion",
        "signals": ["pool"],
        "checks": [
            {
                "id": "pool_at_max",
                "weight": 3,
                "description": "Connection pool utilisation at or near 100%",
                "test": lambda ev: _any(ev, r"pool.*100%|100%.*pool|pool.*max"),
            },
            {
                "id": "pool_wait_dominates",
                "weight": 2,
                "description": "Request time dominated by waiting for a connection",
                "test": lambda ev: _any(ev, r"waiting for a (db )?connection|pool wait|ConnectionWait"),
            },
            {
                "id": "db_healthy",
                "weight": 2,
                "description": "Database CPU and query latency normal — DB itself is healthy",
                "test": lambda ev: _any(ev, r"DB CPU.*normal|database.*healthy|query latency.*normal"),
            },
            {
                "id": "no_recent_deploy",
                "weight": 1,
                "description": "No deploy in the last 24h — change is not the trigger",
                "test": lambda ev: _any(ev, r"no deploy in 24h|no recent deploy|last deploy.*(24 hours|days) ago"),
            },
        ],
        "action": {
            "type": "increase-pool",
            "title": "Increase pool size and add a statement timeout",
            "detail": "Raise the DB connection pool (e.g. 20 -> 50), set a "
                      "30s statement timeout, and move the slow reporting query "
                      "to a read replica. Then fix the slow query itself.",
            "risk": "Medium — raising the pool increases DB load; verify DB CPU stays below 70% after the change.",
        },
    },
    {
        "id": "transient-upstream",
        "title": "Transient upstream blip — false alarm, self-recovered",
        "signals": ["upstream", "transient"],
        "checks": [
            {
                "id": "self_recovered",
                "weight": 3,
                "description": "Error rate returned to baseline on its own, no intervention",
                "test": lambda ev: _any(ev, r"self-recovered|back to .* on its own|recovered.*no intervention"),
            },
            {
                "id": "no_recent_deploy",
                "weight": 1,
                "description": "No deploy or config change near the spike",
                "test": lambda ev: _any(ev, r"no recent change|last deploy.*days ago|no deploy"),
            },
            {
                "id": "upstream_timeout",
                "weight": 2,
                "description": "Failures were timeouts to an upstream dependency, not app errors",
                "test": lambda ev: _any(ev, r"upstream.*timeout|timed out calling upstream"),
            },
            {
                "id": "resources_normal",
                "weight": 2,
                "description": "No resource saturation (pool, CPU, latency all normal after spike)",
                "test": lambda ev: _any(ev, r"resources normal|all resources normal|pool \d+% utilised.*normal|CPU \d+%"),
            },
        ],
        "action": {
            "type": "no-action",
            "title": "No action needed — monitor only",
            "detail": "The spike self-recovered and no resource is saturated. "
                      "Do not restart or roll back a healthy service. Consider "
                      "tuning the alert threshold so a sub-5-minute blip does "
                      "not page again.",
            "risk": "None — no change is proposed.",
        },
    },
    {
        "id": "downstream-slow",
        "title": "Slow downstream dependency",
        "signals": ["downstream", "latency"],
        "checks": [
            {
                "id": "downstream_latency",
                "weight": 3,
                "description": "Latency concentrated in one downstream dependency call",
                "test": lambda ev: _any(ev, r"downstream.*slow|dependency.*latency|spent.*downstream"),
            },
            {
                "id": "own_code_healthy",
                "weight": 1,
                "description": "Own service code shows no errors",
                "test": lambda ev: _any(ev, r"code itself.*no errors|no errors.*own"),
            },
        ],
        "action": {
            "type": "mitigate-downstream",
            "title": "Shed load / circuit-break the slow dependency",
            "detail": "Enable the circuit breaker for the slow dependency, "
                      "serve degraded responses from cache, and page the "
                      "dependency owner.",
            "risk": "Medium — degraded responses may affect users until the dependency recovers.",
        },
    },
]


def _any(events: list[dict], pattern: str) -> list[dict]:
    """Timeline events whose message matches the regex (case-insensitive)."""
    rx = re.compile(pattern, re.IGNORECASE)
    return [e for e in events if rx.search(e["message"])]


def _deploy_within(events: list[dict], minutes: int) -> list[dict]:
    """Deploy events shortly before the alert (t in [-minutes, 0])."""
    alert_t = next((e["t"] for e in events if e["type"] == "alert"), 0)
    return [
        e for e in events
        if e["type"] == "deploy" and -minutes <= (e["t"] - alert_t) <= 0
    ]


def generate_hypotheses(events: list[dict], citations: list[dict]) -> list[dict]:
    """Score every hypothesis definition against the timeline.

    Returns hypotheses sorted by confidence desc, each with evidence,
    counter-evidence and the validation checks that passed/failed.
    """
    scored = []
    for spec in HYPOTHESES:
        passed, failed, evidence = [], [], []
        total_weight = sum(c["weight"] for c in spec["checks"])
        earned = 0
        for check in spec["checks"]:
            matches = check["test"](events)
            if matches:
                earned += check["weight"]
                passed.append(check["description"])
                evidence.extend(
                    {"t": m["t"], "type": m["type"], "source": m["source"],
                     "message": m["message"]} for m in matches
                )
            else:
                failed.append(check["description"])
        confidence = earned / total_weight if total_weight else 0.0
        # Dedupe evidence by message, keep chronological order.
        seen, deduped = set(), []
        for e in sorted(evidence, key=lambda x: x["t"]):
            if e["message"] not in seen:
                seen.add(e["message"])
                deduped.append(e)
        # Attach KB citations whose text supports this hypothesis.
        keywords = " ".join(spec["signals"])
        related = [
            {"doc_id": c["doc_id"], "kind": c["kind"], "title": c["title"],
             "text": c["text"]}
            for c in citations
            if any(k in c["text"].lower() for k in keywords.split())
            or c["doc_id"] in _citations_for(spec["id"])
        ]
        scored.append({
            "id": spec["id"],
            "title": spec["title"],
            "confidence": round(confidence, 3),
            "explanation": _explanation(spec["id"], passed, failed),
            "evidence": deduped,
            "counter_evidence": failed,
            "checks_passed": passed,
            "checks_failed": failed,
            "citations": related,
            "action": spec["action"],
        })
    scored.sort(key=lambda h: h["confidence"], reverse=True)
    return scored


def _citations_for(hypothesis_id: str) -> set[str]:
    """KB docs that are authoritative for a hypothesis (stable mapping)."""
    return {
        "deploy-regression": {"RB-01", "PM-2026-11-04"},
        "pool-exhaustion": {"RB-02", "PM-2026-10-19"},
        "transient-upstream": {"RB-03", "PM-2026-09-27"},
        "downstream-slow": {"RB-04"},
    }.get(hypothesis_id, set())


def _explanation(hypothesis_id: str, passed: list[str], failed: list[str]) -> str:
    base = {
        "deploy-regression": (
            "Errors began within minutes of a deploy, involve a new error class "
            "from the new version, and the previous version was stable."
        ),
        "pool-exhaustion": (
            "The connection pool is saturated while the database itself is "
            "healthy, and request time is dominated by waiting for a connection."
        ),
        "transient-upstream": (
            "The error spike recovered on its own with no intervention, no "
            "recent change, and no saturated resource."
        ),
        "downstream-slow": (
            "Latency is concentrated in a downstream dependency while this "
            "service's own code shows no errors."
        ),
    }[hypothesis_id]
    if failed:
        base += f" Not confirmed: {'; '.join(failed[:2])}."
    return base
