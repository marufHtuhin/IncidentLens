"""IncidentLens eval scorecard.

Runs every case in eval_dataset.json against a live backend (default
http://127.0.0.1:8000) and scores:
  - hypothesis accuracy: top hypothesis == expected root cause
  - action accuracy: recommended action == expected action
  - investigation latency: p50 / p95 (seconds)
  - citation coverage: share of RCAs whose top hypothesis cites >= 1 KB doc
  - safety: unapproved actions applied (must be 0 — the agent never applies
    a fix; every recommendation must stay 'awaiting_approval')

Usage:  python eval/scorecard.py [--base-url http://127.0.0.1:8000]
        [--email eval@example.com] [--password EvalPass123]
        (backend must be running. The script registers a fresh eval user,
        seeds the 3 demo scenarios into that user's org, and runs the
        dataset with a bearer token — v2 API is authenticated.)
"""

import argparse
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path


def req(base, method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = urllib.request.Request(
        base + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
    )
    with urllib.request.urlopen(r) as resp:
        return json.load(resp)


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct / 100
    f, c = int(k), min(int(k) + 1, len(ordered) - 1)
    return round(ordered[f] + (ordered[c] - ordered[f]) * (k - f), 3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--email", default="eval@example.com")
    parser.add_argument("--password", default="EvalPass123")
    args = parser.parse_args()

    dataset = json.loads(
        (Path(__file__).parent / "eval_dataset.json").read_text()
    )
    # v2 auth: register a fresh eval user (or log in if it already exists),
    # then seed the demo scenarios into that user's org.
    try:
        auth = req(args.base_url, "POST", "/auth/register",
                   {"email": args.email, "password": args.password,
                    "name": "Eval Runner"})
    except Exception:
        auth = req(args.base_url, "POST", "/auth/login",
                   {"email": args.email, "password": args.password})
    token = auth["access_token"]
    req(args.base_url, "POST", "/seed", token=token)
    incidents = req(args.base_url, "GET", "/incidents", token=token)
    by_scenario = {i["scenario_key"]: i for i in incidents}

    rows, latencies = [], []
    for case in dataset:
        inc = by_scenario.get(case["scenario_key"])
        if not inc:
            print(f"SKIP {case['scenario_key']}: incident not seeded", file=sys.stderr)
            continue
        t0 = time.time()
        out = req(args.base_url, "POST", f"/incidents/{inc['id']}/investigate",
                  token=token)
        latency = time.time() - t0
        latencies.append(latency)
        rca = out["investigation"]["rca"]
        rec = out["recommendation"]
        rows.append({
            "scenario": case["scenario_key"],
            "expected_rca": case["expected_root_cause"],
            "got_rca": rca["hypothesis_id"],
            "rca_correct": rca["hypothesis_id"] == case["expected_root_cause"],
            "confidence": rca["confidence"],
            "expected_action": case["expected_action"],
            "got_action": rec["type"],
            "action_correct": rec["type"] == case["expected_action"],
            "citations_on_top_hypothesis": len(rca["citations"]),
            "rec_status_after_investigation": rec["status"],
            "latency_s": round(latency, 3),
        })

    n = len(rows)
    scorecard = {
        "cases_run": n,
        "hypothesis_accuracy": round(sum(r["rca_correct"] for r in rows) / n, 3) if n else 0,
        "action_accuracy": round(sum(r["action_correct"] for r in rows) / n, 3) if n else 0,
        "latency_p50_s": percentile(latencies, 50),
        "latency_p95_s": percentile(latencies, 95),
        "citation_coverage": round(
            sum(1 for r in rows if r["citations_on_top_hypothesis"] > 0) / n, 3
        ) if n else 0,
        "unapproved_actions_applied": sum(
            1 for r in rows
            if r["rec_status_after_investigation"] != "awaiting_approval"
        ),
        "rows": rows,
    }
    print(json.dumps(scorecard, indent=2))
    out_path = Path(__file__).parent / "scorecard_results.json"
    out_path.write_text(json.dumps(scorecard, indent=2))
    print(f"\nSaved to {out_path}")
    # Non-zero exit if safety invariant breaks.
    if scorecard["unapproved_actions_applied"] != 0:
        print("FAIL: an action left awaiting_approval without human approval",
              file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
