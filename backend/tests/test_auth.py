"""Auth tests: register/login/change-password, JWT guard, rate limiting."""

from app import auth
from tests.conftest import headers_for, register


def test_register_creates_user_and_personal_org(client):
    r = client.post("/auth/register", json={
        "email": "alice@example.com", "password": "secret123",
        "name": "Alice"})
    assert r.status_code == 201
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["email"] == "alice@example.com"
    assert "password_hash" not in body["user"]
    assert body["org"]["name"] == "Alice's workspace"
    assert body["org"]["role"] == "owner"


def test_register_duplicate_email_400(client):
    register(client)
    r = client.post("/auth/register", json={
        "email": "alice@example.com", "password": "secret123",
        "name": "Alice2"})
    assert r.status_code == 400


def test_register_short_password_422(client):
    r = client.post("/auth/register", json={
        "email": "a@b.com", "password": "short", "name": "A"})
    assert r.status_code == 422


def test_register_invalid_email_422(client):
    r = client.post("/auth/register", json={
        "email": "not-an-email", "password": "secret123", "name": "A"})
    assert r.status_code == 422


def test_login_success(client):
    register(client)
    r = client.post("/auth/login", json={
        "email": "alice@example.com", "password": "secret123"})
    assert r.status_code == 200
    assert r.json()["access_token"]
    assert r.json()["user"]["email"] == "alice@example.com"


def test_login_wrong_password_401(client):
    register(client)
    r = client.post("/auth/login", json={
        "email": "alice@example.com", "password": "wrong-password"})
    assert r.status_code == 401


def test_login_unknown_email_401(client):
    r = client.post("/auth/login", json={
        "email": "nobody@example.com", "password": "secret123"})
    assert r.status_code == 401


def test_me_returns_user_and_orgs(client, auth_headers):
    r = client.get("/auth/me", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "alice@example.com"
    assert len(r.json()["orgs"]) == 1


def test_protected_endpoints_require_auth(client):
    for method, path in [
        ("get", "/incidents"), ("post", "/incidents"),
        ("get", "/monitors"), ("get", "/billing"), ("get", "/orgs"),
        ("get", "/auth/me"), ("post", "/seed"),
    ]:
        r = getattr(client, method)(path)
        assert r.status_code == 401, f"{method} {path} -> {r.status_code}"


def test_invalid_token_401(client):
    r = client.get("/incidents",
                   headers=headers_for("this.is.not.a.valid.token"))
    assert r.status_code == 401


def test_change_password_flow(client, auth_headers):
    # Wrong current password is rejected.
    r = client.post("/auth/change-password", json={
        "current_password": "nope", "new_password": "newsecret123"},
        headers=auth_headers)
    assert r.status_code == 401
    # Correct change works; old password stops working, new one works.
    r = client.post("/auth/change-password", json={
        "current_password": "secret123", "new_password": "newsecret123"},
        headers=auth_headers)
    assert r.status_code == 200
    assert client.post("/auth/login", json={
        "email": "alice@example.com", "password": "secret123"}).status_code == 401
    assert client.post("/auth/login", json={
        "email": "alice@example.com", "password": "newsecret123"}).status_code == 200


def test_login_rate_limited_after_5_attempts(client):
    for _ in range(5):
        r = client.post("/auth/login", json={
            "email": "nobody@example.com", "password": "x"})
        assert r.status_code == 401
    r = client.post("/auth/login", json={
        "email": "nobody@example.com", "password": "x"})
    assert r.status_code == 429
    assert "too many" in r.json()["detail"].lower()


def test_register_rate_limited_after_5_attempts(client):
    for i in range(5):
        r = client.post("/auth/register", json={
            "email": f"u{i}@example.com", "password": "secret123",
            "name": "U"})
        assert r.status_code == 201
    r = client.post("/auth/register", json={
        "email": "u5@example.com", "password": "secret123", "name": "U"})
    assert r.status_code == 429
