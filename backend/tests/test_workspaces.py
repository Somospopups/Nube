from helpers import auth, register


def test_register_creates_personal_workspace(client):
    payload = register(client, "nueva@example.com", "Nora Nueva").json()
    assert payload["user"]["full_name"] == "Nora Nueva"
    assert len(payload["workspaces"]) == 1
    workspace = payload["workspaces"][0]
    assert workspace["role"] == "owner"
    assert workspace["name"].startswith("Consultorio de")


def test_duplicate_email_is_rejected(client):
    assert register(client, "dupe@example.com", "Duplicada").status_code == 200
    response = register(client, "dupe@example.com", "Otra")
    assert response.status_code == 409


def test_login_me_and_logout(client, alice):
    response = client.post(
        "/api/auth/login",
        json={"email": alice["user"]["email"], "password": "password123"},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]

    me = client.get("/api/auth/me", headers=auth(token))
    assert me.status_code == 200
    assert me.json()["user"]["email"] == alice["user"]["email"]

    logout = client.post("/api/auth/logout", headers=auth(token))
    assert logout.status_code == 200
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401


def test_invalid_token_is_rejected(client):
    assert client.get("/api/workspaces", headers=auth("no-soy-un-token")).status_code == 401


def test_create_workspace_and_member_list(client, alice, bob):
    token = alice["access_token"]
    created = client.post(
        "/api/workspaces",
        headers={**auth(token), "X-Workspace-Id": str(alice["workspaces"][0]["id"])},
        json={"name": "Clínica Central"},
    )
    assert created.status_code == 200
    workspace_id = created.json()["id"]

    invited = client.post(
        f"/api/workspaces/{workspace_id}/invites",
        headers={**auth(token), "X-Workspace-Id": str(workspace_id)},
        json={"email": bob["user"]["email"], "role": "assistant"},
    )
    assert invited.status_code == 200
    assert invited.json()["added"] is True

    members = client.get(
        f"/api/workspaces/{workspace_id}/members",
        headers={**auth(token), "X-Workspace-Id": str(workspace_id)},
    )
    assert members.status_code == 200
    assert {m["email"] for m in members.json()} == {alice["user"]["email"], bob["user"]["email"]}


def test_pending_invite_can_be_accepted(client, alice):
    token = alice["access_token"]
    workspace_id = alice["workspaces"][0]["id"]
    invite = client.post(
        f"/api/workspaces/{workspace_id}/invites",
        headers={**auth(token), "X-Workspace-Id": str(workspace_id)},
        json={"email": "carol@example.com", "role": "dentist"},
    )
    assert invite.json()["added"] is False
    raw_token = invite.json()["invite_token"]

    register(client, "carol@example.com", "Carla Nueva")
    login = client.post(
        "/api/auth/login",
        json={"email": "carol@example.com", "password": "password123"},
    )
    carol_token = login.json()["access_token"]

    accepted = client.post(
        f"/api/invites/{raw_token}/accept",
        headers=auth(carol_token),
    )
    assert accepted.status_code == 200
    assert accepted.json()["workspace_id"] == workspace_id

    workspaces = client.get("/api/workspaces", headers=auth(carol_token))
    assert workspace_id in [w["id"] for w in workspaces.json()]
