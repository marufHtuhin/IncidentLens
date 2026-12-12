"""Multi-tenancy tests: cross-org isolation, org switching, invites."""

from tests.conftest import headers_for, register


def _create_incident(client, headers, title="test incident"):
    r = client.post("/incidents", json={
        "title": title, "service": "checkout-api", "severity": "high",
        "alert": "5xx spike"}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_cross_user_incident_isolated(client):
    alice = register(client, email="alice@example.com")
    bob = register(client, email="bob@example.com", name="Bob")
    ah, bh = headers_for(alice["access_token"]), headers_for(bob["access_token"])
    inc = _create_incident(client, ah)
    # Bob cannot see, open, investigate or decide on Alice's incident.
    assert client.get(f"/incidents/{inc['id']}", headers=bh).status_code == 404
    assert client.get("/incidents", headers=bh).json() == []
    assert client.post(f"/incidents/{inc['id']}/investigate",
                       headers=bh).status_code == 404
    assert client.post(f"/incidents/{inc['id']}/approve", json={},
                       headers=bh).status_code == 404
    # Alice still can.
    assert client.get(f"/incidents/{inc['id']}", headers=ah).status_code == 200


def test_seed_is_org_scoped(client):
    alice = register(client, email="alice@example.com")
    bob = register(client, email="bob@example.com", name="Bob")
    ah, bh = headers_for(alice["access_token"]), headers_for(bob["access_token"])
    assert len(client.post("/seed", headers=ah).json()["incidents"]) == 3
    assert len(client.post("/seed", headers=bh).json()["incidents"]) == 3
    alice_ids = {i["id"] for i in client.get("/incidents", headers=ah).json()}
    bob_ids = {i["id"] for i in client.get("/incidents", headers=bh).json()}
    assert len(alice_ids) == 3 and len(bob_ids) == 3
    assert alice_ids.isdisjoint(bob_ids)


def test_orgs_list_and_switch(client, auth_ctx):
    headers, user, org = auth_ctx
    # Create a second org; Alice owns both.
    r = client.post("/orgs", json={"name": "Second Org"}, headers=headers)
    assert r.status_code == 201
    org2 = r.json()
    orgs = client.get("/orgs", headers=headers).json()
    assert {o["id"] for o in orgs} == {org["id"], org2["id"]}
    # Switch to org2: new token is scoped there.
    r = client.post(f"/orgs/{org2['id']}/switch", headers=headers)
    assert r.status_code == 200
    h2 = headers_for(r.json()["access_token"])
    assert r.json()["org"]["id"] == org2["id"]
    # Incident created under org2 is invisible under org1's token.
    inc = _create_incident(client, h2, title="in org2")
    assert client.get(f"/incidents/{inc['id']}", headers=headers).status_code == 404
    assert client.get(f"/incidents/{inc['id']}", headers=h2).status_code == 200
    assert client.get("/incidents", headers=headers).json() == []


def test_switch_to_unjoined_org_403(client):
    alice = register(client, email="alice@example.com")
    bob = register(client, email="bob@example.com", name="Bob")
    bob_org = bob["org"]["id"]
    r = client.post(f"/orgs/{bob_org}/switch",
                    headers=headers_for(alice["access_token"]))
    assert r.status_code == 403


def test_members_endpoint(client, auth_ctx):
    headers, user, org = auth_ctx
    r = client.get(f"/orgs/{org['id']}/members", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.json()[0]["email"] == "alice@example.com"
    assert r.json()[0]["role"] == "owner"
    # Non-member gets 403.
    bob = register(client, email="bob@example.com", name="Bob")
    r = client.get(f"/orgs/{org['id']}/members",
                   headers=headers_for(bob["access_token"]))
    assert r.status_code == 403


def test_invite_placeholder_records_without_email(client, auth_ctx):
    headers, user, org = auth_ctx
    r = client.post(f"/orgs/{org['id']}/invite",
                    json={"email": "new@example.com", "role": "member"},
                    headers=headers)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new@example.com"
    assert body["status"] == "pending"
    assert body["email_sent"] is False
    assert "No email was sent" in body["message"]
    assert body["token"]


def test_invite_requires_owner(client, auth_ctx):
    headers, user, org = auth_ctx
    # Make Bob a plain member of Alice's org, then he cannot invite.
    from app import db
    bob = register(client, email="bob@example.com", name="Bob")
    db.add_membership(bob["user"]["id"], org["id"], role="member")
    # Switch Bob's token to Alice's org so the role check is what fires.
    r = client.post(f"/orgs/{org['id']}/switch",
                    headers=headers_for(bob["access_token"]))
    assert r.status_code == 200
    bob_in_alice_org = headers_for(r.json()["access_token"])
    r = client.post(f"/orgs/{org['id']}/invite",
                    json={"email": "x@example.com", "role": "member"},
                    headers=bob_in_alice_org)
    assert r.status_code == 403


def test_monitors_cross_org_404(client):
    alice = register(client, email="alice@example.com")
    bob = register(client, email="bob@example.com", name="Bob")
    ah, bh = headers_for(alice["access_token"]), headers_for(bob["access_token"])
    mon = client.post("/monitors", json={
        "name": "api", "url": "http://127.0.0.1:9/"}, headers=ah).json()
    assert client.get(f"/monitors/{mon['id']}", headers=bh).status_code == 404
    assert client.get("/monitors", headers=bh).json() == []
    assert client.delete(f"/monitors/{mon['id']}", headers=bh).status_code == 404
