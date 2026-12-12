"""Monitor tests: CRUD + background checker with mocked httpx transport.
No real network calls anywhere in this file."""

import httpx

from app import checker, db
from tests.conftest import headers_for


def _mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _ok_handler(request):
    return httpx.Response(200, json={"ok": True})


def _fail_handler(request):
    return httpx.Response(500, json={"error": "boom"})


def _make_monitor(client, headers, name="api", url="http://example.com/health",
                  failure_threshold=2):
    r = client.post("/monitors", json={
        "name": name, "url": url,
        "failure_threshold": failure_threshold}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_monitor_crud(client, auth_ctx):
    headers, user, org = auth_ctx
    mon = _make_monitor(client, headers)
    assert mon["consecutive_failures"] == 0
    assert mon["is_active"] is True
    assert len(client.get("/monitors", headers=headers).json()) == 1
    got = client.get(f"/monitors/{mon['id']}", headers=headers).json()
    assert got["name"] == "api" and got["checks"] == []
    r = client.patch(f"/monitors/{mon['id']}",
                     json={"name": "api-renamed", "is_active": False},
                     headers=headers)
    assert r.status_code == 200
    assert r.json()["name"] == "api-renamed"
    assert r.json()["is_active"] is False
    r = client.delete(f"/monitors/{mon['id']}", headers=headers)
    assert r.status_code == 204
    assert client.get(f"/monitors/{mon['id']}", headers=headers).status_code == 404


def test_monitor_create_validation(client, auth_headers):
    r = client.post("/monitors", json={"name": "", "url": "x"},
                    headers=auth_headers)
    assert r.status_code == 422


def test_check_monitor_success_records_latency(auth_ctx):
    headers, user, org = auth_ctx
    mon = db.create_monitor(org["id"], "api", "http://example.com/health")
    result = checker.check_monitor(mon["id"], client=_mock_client(_ok_handler))
    check = result["check"]
    assert check["ok"] is True
    assert check["status_code"] == 200
    assert check["latency_ms"] is not None and check["latency_ms"] >= 0
    assert result["monitor"]["consecutive_failures"] == 0
    assert result["monitor"]["last_status"] == "up"
    assert result["incident"] is None


def test_check_monitor_failure_then_recovery(auth_ctx):
    headers, user, org = auth_ctx
    mon = db.create_monitor(org["id"], "api", "http://example.com/health",
                            failure_threshold=2)
    fail = _mock_client(_fail_handler)
    ok = _mock_client(_ok_handler)
    r1 = checker.check_monitor(mon["id"], client=fail)
    assert r1["check"]["ok"] is False
    assert r1["monitor"]["consecutive_failures"] == 1
    assert r1["incident"] is None  # threshold is 2
    r2 = checker.check_monitor(mon["id"], client=ok)
    assert r2["monitor"]["consecutive_failures"] == 0
    assert r2["monitor"]["last_status"] == "up"


def test_checker_opens_incident_after_consecutive_failures(auth_ctx):
    headers, user, org = auth_ctx
    mon = db.create_monitor(org["id"], "flaky-api",
                            "http://example.com/health", failure_threshold=2)
    fail = _mock_client(_fail_handler)
    r1 = checker.check_monitor(mon["id"], client=fail)
    assert r1["incident"] is None
    r2 = checker.check_monitor(mon["id"], client=fail)
    inc = r2["incident"]
    assert inc is not None
    assert inc["monitor_id"] == mon["id"]
    assert inc["org_id"] == org["id"]
    assert inc["status"] == "investigated"  # auto-investigation ran
    assert inc["recommendation"]["status"] == "awaiting_approval"
    # No duplicate incident while the first is still open.
    r3 = checker.check_monitor(mon["id"], client=fail)
    assert r3["incident"] is None
    assert len([i for i in db.list_incidents(org_id=org["id"])
                if i["monitor_id"] == mon["id"]]) == 1


def test_checker_connection_error_counts_as_failure(auth_ctx):
    headers, user, org = auth_ctx
    mon = db.create_monitor(org["id"], "unreachable",
                            "http://127.0.0.1:9/health", failure_threshold=1)

    def _refused(request):
        raise httpx.ConnectError("connection refused", request=request)

    r = checker.check_monitor(mon["id"], client=_mock_client(_refused))
    assert r["check"]["ok"] is False
    assert r["check"]["status_code"] is None
    assert "ConnectError" in (r["check"]["error"] or "")
    assert r["incident"] is not None  # threshold 1


def test_manual_check_endpoint_uses_mocked_transport(client, auth_ctx,
                                                     monkeypatch):
    headers, user, org = auth_ctx
    mon = _make_monitor(client, headers)
    monkeypatch.setattr(checker, "_client_factory",
                        lambda: _mock_client(_ok_handler))
    r = client.post(f"/monitors/{mon['id']}/check", headers=headers)
    assert r.status_code == 200
    assert r.json()["check"]["ok"] is True
    assert r.json()["monitor"]["last_status"] == "up"


def test_manual_check_unknown_monitor_404(client, auth_headers):
    r = client.post("/monitors/nope/check", headers=auth_headers)
    assert r.status_code == 404


def test_run_monitor_checks_sweeps_all_active(auth_ctx):
    headers, user, org = auth_ctx
    m1 = db.create_monitor(org["id"], "a", "http://example.com/1")
    m2 = db.create_monitor(org["id"], "b", "http://example.com/2")
    db.update_monitor(m2["id"], org["id"], is_active=False)
    results = checker.run_monitor_checks(client=_mock_client(_ok_handler))
    assert {r["monitor"]["id"] for r in results} == {m1["id"]}
