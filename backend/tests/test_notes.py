from helpers import auth, register

from app.db import SessionLocal
from app.models import AuditLog


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def note_payload(**overrides):
    payload = {
        "title": "Primera consulta",
        "summary": "Paciente consulta por dolor en molar superior derecho.",
        "cleaned_text": "Paciente consulta por dolor en molar superior derecho.",
        "priority": "alta",
        "tags": ["dolor", "urgencia"],
        "commands": [{"text": "Avisar a Lucía", "verb": "avisar", "object": "recepción", "value": None, "recipient": "Lucía"}],
        "patient_id": None,
    }
    payload.update(overrides)
    return payload


def test_note_crud_and_audit(client, alice):
    token = alice["access_token"]
    workspace_id = alice["workspaces"][0]["id"]
    headers = {**auth(token), "X-Workspace-Id": str(workspace_id)}

    created = client.post("/api/notes", headers=headers, json=note_payload())
    assert created.status_code == 200, created.text
    note_id = created.json()["id"]
    assert created.json()["commands"][0]["recipient"] == "Lucía"

    listed = client.get("/api/notes", headers=headers)
    assert [n["id"] for n in listed.json()] == [note_id]

    fetched = client.get(f"/api/notes/{note_id}", headers=headers)
    assert fetched.status_code == 200

    updated = client.patch(
        f"/api/notes/{note_id}", headers=headers, json={"priority": "alta", "summary": "Resumen corregido"}
    )
    assert updated.status_code == 200
    assert updated.json()["summary"] == "Resumen corregido"

    deleted = client.delete(f"/api/notes/{note_id}", headers=headers)
    assert deleted.status_code == 200
    assert client.get("/api/notes", headers=headers).json() == []

    with SessionLocal() as db:
        rows = db.query(AuditLog).filter(AuditLog.workspace_id == workspace_id).all()
        actions = [row.action for row in rows]
        assert "note.created" in actions
        assert "note.updated" in actions
        assert "note.deleted" in actions


def test_notes_are_isolated_between_workspaces(client, alice, bob):
    alice_token = alice["access_token"]
    alice_workspace = alice["workspaces"][0]["id"]
    bob_token = bob["access_token"]
    bob_workspace = bob["workspaces"][0]["id"]

    created = client.post(
        "/api/notes",
        headers={**auth(alice_token), "X-Workspace-Id": str(alice_workspace)},
        json=note_payload(),
    )
    note_id = created.json()["id"]

    # Bob no pertenece al espacio de A: no puede ni listar ni leer ni editar.
    for method, url, kwargs in [
        ("get", "/api/notes", {}),
        ("get", f"/api/notes/{note_id}", {}),
        ("patch", f"/api/notes/{note_id}", {"json": {"summary": "filtrado"}}),
        ("delete", f"/api/notes/{note_id}", {}),
    ]:
        response = getattr(client, method)(
            url, headers={**auth(bob_token), "X-Workspace-Id": str(alice_workspace)}, **kwargs
        )
        assert response.status_code == 403, (method, url, response.status_code)

    # El espacio propio de Bob sigue vacío y operable.
    own = client.get("/api/notes", headers={**auth(bob_token), "X-Workspace-Id": str(bob_workspace)})
    assert own.status_code == 200
    assert own.json() == []

    # Y la nota original sigue intacta.
    still = client.get(f"/api/notes/{note_id}", headers={**auth(alice_token), "X-Workspace-Id": str(alice_workspace)})
    assert still.status_code == 200
    assert still.json()["summary"] == note_payload()["summary"]


def test_workspace_header_is_required(client, alice):
    token = alice["access_token"]
    response = client.get("/api/notes", headers=auth(token))
    assert response.status_code == 400


def test_assistant_cannot_delete_notes_but_owner_can(client, alice, bob):
    alice_token = alice["access_token"]
    workspace_id = alice["workspaces"][0]["id"]
    client.post(
        f"/api/workspaces/{workspace_id}/invites",
        headers={**auth(alice_token), "X-Workspace-Id": str(workspace_id)},
        json={"email": bob["user"]["email"], "role": "assistant"},
    )
    bob_token = bob["access_token"]

    created = client.post(
        "/api/notes",
        headers={**auth(alice_token), "X-Workspace-Id": str(workspace_id)},
        json=note_payload(),
    )
    note_id = created.json()["id"]

    forbidden = client.delete(
        f"/api/notes/{note_id}",
        headers={**auth(bob_token), "X-Workspace-Id": str(workspace_id)},
    )
    assert forbidden.status_code == 403

    allowed = client.delete(
        f"/api/notes/{note_id}",
        headers={**auth(alice_token), "X-Workspace-Id": str(workspace_id)},
    )
    assert allowed.status_code == 200


def test_process_returns_draft_without_persisting(client, alice):
    token = alice["access_token"]
    workspace_id = alice["workspaces"][0]["id"]
    headers = {**auth(token), "X-Workspace-Id": str(workspace_id)}

    response = client.post(
        "/api/process",
        headers=headers,
        json={"text": "Cambia el precio del tratamiento de 120000 a 150000 y avisar a Lucía"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["commands"], payload
    assert payload["commands"][0]["verb"] == "cambiar"

    # El borrador no se guarda hasta que el usuario lo confirma.
    assert client.get("/api/notes", headers=headers).json() == []


def test_process_rejects_empty_text(client, alice):
    token = alice["access_token"]
    response = client.post(
        "/api/process",
        headers={**auth(token), "X-Workspace-Id": str(alice["workspaces"][0]["id"])},
        json={"text": "   "},
    )
    assert response.status_code == 400
