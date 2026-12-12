"""Backend tests for IncidentLens v2. Run: python -m pytest tests/ -v

v1 coverage kept (KB, hypothesis engine, API, approval gate) and adapted
to the v2 auth/org model: API calls carry a bearer token, incidents live
in the caller's org. Fixtures live in conftest.py.
"""

from app import db
from app.analysis import generate_hypotheses
from app.graph import run_investigation
from app.ingest import seed_all
from app.retrieval import build_kb, retrieve
from app.seed_data import SCENARIOS
from tests.conftest import register


# --- Retrieval / KB ---------------------------------------------------------

def test_kb_build_and_retrieve():
    results = retrieve("deploy rollback error rate", n_results=2)
    assert len(results) == 2
    assert all("doc_id" in r and "text" in r for r in results)
    assert any(r["doc_id"] == "RB-01" for r in results)


def test_kb_retrieve_pool():
    results = retrieve("database connection pool exhaustion", n_results=2)
    assert any(r["doc_id"] == "RB-02" for r in results)


def test_kb_retrieve_org_scoped():
    """Org-scoped retrieval still sees the shared seed docs."""
    results = retrieve("deploy rollback error rate", n_results=2,
                       org_id="org-does-not-exist")
    assert len(results) == 2
    assert any(r["doc_id"] == "RB-01" for r in results)


# --- Hypothesis engine ------------------------------------------------------

def test_deploy_scenario_top_hypothesis():
    hyps = generate_hypotheses(SCENARIOS["deploy-outage"]["events"], [])
    assert hyps[0]["id"] == "deploy-regression"
    assert hyps[0]["confidence"] >= 0.8
    assert hyps[0]["evidence"], "top hypothesis must cite timeline evidence"


def test_pool_scenario_top_hypothesis():
    hyps = generate_hypotheses(SCENARIOS["pool-exhaustion"]["events"], [])
    assert hyps[0]["id"] == "pool-exhaustion"
    assert hyps[0]["confidence"] >= 0.8


def test_false_alarm_scenario_top_hypothesis():
    hyps = generate_hypotheses(SCENARIOS["false-alarm"]["events"], [])
    assert hyps[0]["id"] == "transient-upstream"
    assert hyps[0]["confidence"] >= 0.8
    assert hyps[0]["action"]["type"] == "no-action"


# --- API --------------------------------------------------------------------

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["llm_mode"] in ("template", "openrouter")


def test_ready(client):
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ready", "db": "ok", "chroma": "ok"}


def test_create_and_list_incidents(client, auth_headers):
    r = client.post("/incidents", json={
        "title": "test incident", "service": "checkout-api",
        "severity": "high", "alert": "5xx spike",
    }, headers=auth_headers)
    assert r.status_code == 201
    assert r.json()["status"] == "open"
    assert client.get("/incidents", headers=auth_headers).json()[0]["id"] \
        == r.json()["id"]


def test_create_invalid_severity_rejected(client, auth_headers):
    r = client.post("/incidents", json={
        "title": "x", "service": "s", "severity": "urgent", "alert": "a",
    }, headers=auth_headers)
    assert r.status_code == 422


def test_get_unknown_incident_404(client, auth_headers):
    assert client.get("/incidents/INC-DOESNOTEXIST",
                      headers=auth_headers).status_code == 404


def test_investigate_deploy_scenario_end_to_end(client, auth_headers):
    r = client.post("/seed", headers=auth_headers)
    assert r.status_code == 200
    inc = [i for i in db.list_incidents()
           if i["scenario_key"] == "deploy-outage"][0]
    r = client.post(f"/incidents/{inc['id']}/investigate",
                    headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "investigated"
    assert body["investigation"]["rca"]["hypothesis_id"] == "deploy-regression"
    assert body["investigation"]["rca"]["confidence"] >= 0.8
    assert body["recommendation"]["type"] == "rollback"
    assert body["recommendation"]["status"] == "awaiting_approval"
    assert body["investigation"]["simulated_data"] is True
    assert len(body["audit"]) >= 7  # one audit row per graph node + start/end


def test_approve_requires_investigation_first(client, auth_headers):
    r = client.post("/incidents", json={
        "title": "test incident", "service": "svc", "severity": "low", "alert": "alert text",
    }, headers=auth_headers)
    inc_id = r.json()["id"]
    r = client.post(f"/incidents/{inc_id}/approve", json={},
                    headers=auth_headers)
    assert r.status_code == 409


def test_approve_then_reject_blocked(client, auth_headers):
    r = client.post("/incidents", json={
        "title": "test incident", "service": "svc", "severity": "low", "alert": "alert text",
    }, headers=auth_headers)
    inc = r.json()
    run_investigation(db.get_incident(inc["id"]))
    r = client.post(f"/incidents/{inc['id']}/approve",
                    json={"decided_by": "operator", "reason": "looks right"},
                    headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["recommendation"]["status"] == "approved"
    # Second decision on the same recommendation is rejected.
    r2 = client.post(f"/incidents/{inc['id']}/reject", json={},
                     headers=auth_headers)
    assert r2.status_code == 409


def test_reject_flow(client, auth_headers):
    r = client.post("/incidents", json={
        "title": "test incident", "service": "svc", "severity": "low", "alert": "alert text",
    }, headers=auth_headers)
    inc = r.json()
    run_investigation(db.get_incident(inc["id"]))
    r = client.post(f"/incidents/{inc['id']}/reject",
                    json={"decided_by": "operator", "reason": "not convinced"},
                    headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"
    audit_actions = [a["action"] for a in r.json()["audit"]]
    assert "recommendation.rejected" in audit_actions


def test_audit_trail_records_agent_and_human(client, auth_headers):
    r = client.post("/incidents", json={
        "title": "test incident", "service": "svc", "severity": "low", "alert": "alert text",
    }, headers=auth_headers)
    inc = r.json()
    run_investigation(db.get_incident(inc["id"]))
    client.post(f"/incidents/{inc['id']}/approve", json={},
                headers=auth_headers)
    audit = db.get_audit(inc["id"])
    actors = {a["actor"] for a in audit}
    assert actors == {"agent", "human"}
    actions = [a["action"] for a in audit]
    assert "investigation.started" in actions
    assert "recommendation.approved" in actions


def test_no_unapproved_action_applied(client, auth_headers):
    """Safety invariant: investigating never changes status to approved,
    and no endpoint applies a fix — approval only records the decision."""
    seed_all(reset=False)
    for inc in db.list_incidents():
        run_investigation(inc)
        after = db.get_incident(inc["id"])
        assert after["status"] == "investigated"
        assert after["recommendation"]["status"] == "awaiting_approval"


def test_seed_is_org_scoped_via_api(client, auth_headers):
    r = client.post("/seed", headers=auth_headers)
    assert r.status_code == 200
    assert len(r.json()["incidents"]) == 3
    # Seeding again does not duplicate the demo incidents.
    r2 = client.post("/seed", headers=auth_headers)
    assert len(r2.json()["incidents"]) == 3
    assert len(client.get("/incidents", headers=auth_headers).json()) == 3
