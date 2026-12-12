"""v3.0.0 production behaviour: /seed locked in production,
simulated_data flag accuracy, Postgres URL normalization."""

from app import config
from tests.conftest import headers_for, register


def test_seed_disabled_in_production(client, monkeypatch):
    data = register(client)
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    r = client.post("/seed", headers=headers_for(data["access_token"]))
    assert r.status_code == 403, r.text
    assert "disabled in production" in r.json()["detail"]


def test_seed_allowed_outside_production(client):
    data = register(client)
    r = client.post("/seed", headers=headers_for(data["access_token"]))
    assert r.status_code == 200, r.text
    assert len(r.json()["incidents"]) == 3


def test_health_simulated_data_false(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["simulated_data"] is False
    assert r.json()["version"] == "3.0.0"


def test_manual_incident_not_simulated(client):
    data = register(client)
    h = headers_for(data["access_token"])
    r = client.post("/incidents", headers=h, json={
        "title": "api latency spike", "service": "api",
        "severity": "high", "alert": "p95 latency above threshold"})
    assert r.status_code == 201, r.text
    inc_id = r.json()["id"]
    r = client.post(f"/incidents/{inc_id}/investigate", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["investigation"]["simulated_data"] is False


def test_seeded_incident_is_simulated(client):
    data = register(client)
    h = headers_for(data["access_token"])
    client.post("/seed", headers=h)
    incidents = client.get("/incidents", headers=h).json()
    seeded = [i for i in incidents if i.get("scenario_key")]
    assert seeded, incidents
    r = client.post(f"/incidents/{seeded[0]['id']}/investigate", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["investigation"]["simulated_data"] is True


def test_postgres_url_normalization():
    n = config.normalize_database_url
    assert n("postgres://u:p@host:5432/db") == \
        "postgresql+psycopg://u:p@host:5432/db"
    assert n("postgresql://u:p@host/db?sslmode=require") == \
        "postgresql+psycopg://u:p@host/db?sslmode=require"
    # Already explicit driver / other dialects untouched
    assert n("postgresql+psycopg://u:p@host/db") == \
        "postgresql+psycopg://u:p@host/db"
    assert n("sqlite:////tmp/x.db") == "sqlite:////tmp/x.db"
