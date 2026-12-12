"""Plan limits & billing tests: Free monitor cap, investigation quota,
Stripe test-mode behaviour (no real keys, no real charges)."""

from app import db
from tests.conftest import headers_for


def _make_monitor(client, headers, name="api"):
    r = client.post("/monitors", json={
        "name": name, "url": "http://127.0.0.1:9/"}, headers=headers)
    return r


def _make_incident(client, headers):
    r = client.post("/incidents", json={
        "title": "test incident", "service": "svc", "severity": "low", "alert": "alert text"},
        headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_billing_shows_free_plan_and_limits(client, auth_ctx):
    headers, user, org = auth_ctx
    r = client.get("/billing", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["plan"] == "free"
    assert body["usage"]["investigations_limit"] == 10
    assert body["usage"]["monitors_limit"] == 3
    assert body["usage"]["investigations_used"] == 0
    assert body["stripe_configured"] is False


def test_free_monitor_limit_3_ok_4th_403(client, auth_ctx):
    headers, user, org = auth_ctx
    for i in range(3):
        assert _make_monitor(client, headers, f"api-{i}").status_code == 201
    r = _make_monitor(client, headers, "api-3")
    assert r.status_code == 403
    assert "monitor limit" in r.json()["detail"]
    assert len(client.get("/monitors", headers=headers).json()) == 3


def test_investigation_quota_402(client, auth_ctx):
    headers, user, org = auth_ctx
    inc = _make_incident(client, headers)
    db.set_usage(org["id"], db.current_month(), 10)  # quota exhausted
    r = client.post(f"/incidents/{inc['id']}/investigate", headers=headers)
    assert r.status_code == 402
    assert "quota" in r.json()["detail"]


def test_investigation_increments_usage(client, auth_ctx):
    headers, user, org = auth_ctx
    inc = _make_incident(client, headers)
    r = client.post(f"/incidents/{inc['id']}/investigate", headers=headers)
    assert r.status_code == 200
    assert db.get_usage(org["id"]) == 1
    assert client.get("/billing", headers=headers).json()["usage"][
        "investigations_used"] == 1


def test_checkout_without_stripe_key_503(client, auth_ctx):
    headers, user, org = auth_ctx
    r = client.post("/billing/checkout", json={}, headers=headers)
    assert r.status_code == 503
    assert r.json()["detail"] == "Stripe not configured"


def test_webhook_promotes_org_to_pro_and_lifts_monitor_limit(client, auth_ctx):
    headers, user, org = auth_ctx
    for i in range(3):
        assert _make_monitor(client, headers, f"api-{i}").status_code == 201
    assert _make_monitor(client, headers, "api-3").status_code == 403
    # Simulate Stripe checkout.session.completed (no webhook secret set in
    # tests, so the event is accepted + logged — see MIGRATION.md).
    r = client.post("/billing/webhook", json={
        "type": "checkout.session.completed",
        "data": {"object": {
            "metadata": {"org_id": org["id"]},
            "customer": "cus_test123",
            "subscription": "sub_test123",
        }},
    })
    assert r.status_code == 200
    assert r.json()["handled"] is True
    billing = client.get("/billing", headers=headers).json()
    assert billing["plan"] == "pro"
    assert billing["usage"]["monitors_limit"] is None
    # 4th monitor now allowed.
    assert _make_monitor(client, headers, "api-3").status_code == 201


def test_webhook_subscription_deleted_downgrades_to_free(client, auth_ctx):
    headers, user, org = auth_ctx
    client.post("/billing/webhook", json={
        "type": "checkout.session.completed",
        "data": {"object": {
            "metadata": {"org_id": org["id"]},
            "customer": "cus_test123",
            "subscription": "sub_test123",
        }},
    })
    assert client.get("/billing", headers=headers).json()["plan"] == "pro"
    r = client.post("/billing/webhook", json={
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_test123", "status": "canceled"}},
    })
    assert r.status_code == 200
    assert client.get("/billing", headers=headers).json()["plan"] == "free"


def test_webhook_unknown_event_acknowledged(client):
    r = client.post("/billing/webhook", json={
        "type": "invoice.paid", "data": {"object": {}}})
    assert r.status_code == 200
    assert r.json()["handled"] is False
