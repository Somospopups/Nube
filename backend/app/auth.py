"""Registro, sesión, espacios de trabajo e invitaciones."""
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .config import INVITE_TTL_DAYS, SESSION_TTL_DAYS
from .db import get_db
from .deps import (
    audit_event,
    get_current_user,
    issue_session,
    membership_for,
    require_membership,
    serialize_membership,
    validate_credentials,
    workspace_id_from_header,
)
from .models import Invite, Membership, Session as SessionRow, User, Workspace
from .security import hash_password, hash_token, invite_expiry, new_token, verify_password

router = APIRouter(prefix="/api")


def _user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "created_at": user.created_at.isoformat() + "Z",
    }


def _workspaces_payload(db: Session, user: User) -> list[dict]:
    rows = (
        db.query(Workspace, Membership)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .filter(Membership.user_id == user.id)
        .order_by(Workspace.name)
        .all()
    )
    return [
        {
            "id": workspace.id,
            "name": workspace.name,
            "role": membership.role,
            "created_at": workspace.created_at.isoformat() + "Z",
        }
        for workspace, membership in rows
    ]


def _auth_payload(db: Session, user: User, token: str) -> dict:
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _user_payload(user),
        "workspaces": _workspaces_payload(db, user),
    }


@router.post("/auth/register")
def register(payload: dict, db: Session = Depends(get_db)) -> dict:
    email = str(payload.get("email", "")).strip().lower()
    password = str(payload.get("password", ""))
    full_name = str(payload.get("full_name", "")).strip()
    validate_credentials(email, password, full_name)

    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Ese correo ya está registrado")

    user = User(email=email, password_hash=hash_password(password), full_name=full_name)
    db.add(user)
    db.flush()

    workspace = Workspace(name=f"Consultorio de {full_name}")
    db.add(workspace)
    db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=user.id, role="owner"))
    token = issue_session(db, user.id)
    audit_event(db, workspace.id, user.id, "user.registered", entity="workspace", entity_id=workspace.id)
    db.commit()
    return _auth_payload(db, user, token)


@router.post("/auth/login")
def login(payload: dict, db: Session = Depends(get_db)) -> dict:
    email = str(payload.get("email", "")).strip().lower()
    password = str(payload.get("password", ""))
    user = db.query(User).filter(User.email == email).first()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Correo o contraseña incorrectos")
    token = issue_session(db, user.id)
    db.commit()
    return _auth_payload(db, user, token)


@router.post("/auth/logout")
def logout(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        if token:
            session = db.query(SessionRow).filter(SessionRow.token_hash == hash_token(token)).first()
            if session:
                db.delete(session)
                db.commit()
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return {"user": _user_payload(user), "workspaces": _workspaces_payload(db, user)}


@router.get("/workspaces")
def list_workspaces(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list:
    return _workspaces_payload(db, user)


@router.post("/workspaces")
def create_workspace(
    payload: dict,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    name = str(payload.get("name", "")).strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Indica un nombre para el espacio")
    workspace = Workspace(name=name)
    db.add(workspace)
    db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=user.id, role="owner"))
    audit_event(db, workspace.id, user.id, "workspace.created", entity="workspace", entity_id=workspace.id)
    db.commit()
    return {
        "id": workspace.id,
        "name": workspace.name,
        "role": "owner",
        "created_at": workspace.created_at.isoformat() + "Z",
    }


@router.get("/workspaces/{workspace_id}/members")
def list_members(
    workspace_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list:
    require_membership(workspace_id, user, db)
    rows = (
        db.query(Membership, User)
        .join(User, User.id == Membership.user_id)
        .filter(Membership.workspace_id == workspace_id)
        .order_by(User.full_name)
        .all()
    )
    return [
        {
            "user_id": member.id,
            "email": person.email,
            "full_name": person.full_name,
            "role": member.role,
            "created_at": member.created_at.isoformat() + "Z",
        }
        for member, person in rows
    ]


@router.post("/workspaces/{workspace_id}/invites")
def invite_member(
    workspace_id: int,
    payload: dict,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    membership = require_membership(workspace_id, user, db)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Solo el propietario puede invitar")
    email = str(payload.get("email", "")).strip().lower()
    role = str(payload.get("role", "dentist"))
    if role not in ("owner", "dentist", "assistant"):
        raise HTTPException(status_code=400, detail="Rol no válido")
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Correo no válido")

    existing = db.query(User).filter(User.email == email).first()
    if existing:
        if membership_for(db, workspace_id, existing.id):
            raise HTTPException(status_code=409, detail="Ese usuario ya pertenece al espacio")
        db.add(Membership(workspace_id=workspace_id, user_id=existing.id, role=role))
        audit_event(db, workspace_id, user.id, "member.invited", entity="membership",
                    detail={"invited_user_id": existing.id, "role": role})
        db.commit()
        return {"added": True, "email": email, "role": role}

    token = new_token()
    invite = Invite(
        workspace_id=workspace_id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        expires_at=invite_expiry(),
    )
    db.add(invite)
    audit_event(db, workspace_id, user.id, "member.invited", entity="invite",
                detail={"email": email, "role": role})
    db.commit()
    return {
        "added": False,
        "email": email,
        "role": role,
        "invite_token": token,
        "expires_in_days": INVITE_TTL_DAYS,
    }


@router.post("/invites/{token}/accept")
def accept_invite(
    token: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    invite = db.query(Invite).filter(Invite.token_hash == hash_token(token)).first()
    if invite is None or invite.expires_at <= datetime.utcnow():
        raise HTTPException(status_code=410, detail="El enlace de invitación no es válido o venció")
    if invite.email.lower() != user.email.lower():
        raise HTTPException(status_code=403, detail="El enlace no corresponde a tu correo")
    if membership_for(db, invite.workspace_id, user.id):
        raise HTTPException(status_code=409, detail="Ya perteneces a ese espacio")
    db.add(Membership(workspace_id=invite.workspace_id, user_id=user.id, role=invite.role))
    db.delete(invite)
    audit_event(db, invite.workspace_id, user.id, "member.accepted",
                entity="membership", detail={"role": invite.role})
    db.commit()
    workspace = db.query(Workspace).filter(Workspace.id == invite.workspace_id).first()
    return {"workspace_id": workspace.id, "name": workspace.name, "role": invite.role}


@router.delete("/workspaces/{workspace_id}/members/{user_id}")
def remove_member(
    workspace_id: int,
    user_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    membership = require_membership(workspace_id, user, db)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Solo el propietario puede quitar miembros")
    if user_id == user.id:
        raise HTTPException(status_code=409, detail="El propietario no puede quitarse a sí mismo")
    target = membership_for(db, workspace_id, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Miembro no encontrado")
    if target.role == "owner":
        owners = (
            db.query(Membership)
            .filter(Membership.workspace_id == workspace_id, Membership.role == "owner")
            .count()
        )
        if owners <= 1:
            raise HTTPException(status_code=409, detail="No puede quedar el espacio sin propietario")
    db.delete(target)
    audit_event(db, workspace_id, user.id, "member.removed", entity="membership",
                detail={"removed_user_id": user_id})
    db.commit()
    return {"ok": True}


@router.delete("/workspaces/{workspace_id}")
def delete_workspace(
    workspace_id: int,
    payload: dict,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    membership = require_membership(workspace_id, user, db)
    if membership.role != "owner":
        raise HTTPException(status_code=403, detail="Solo el propietario puede borrar el espacio")
    if payload.get("confirm") != "DELETE":
        raise HTTPException(
            status_code=400,
            detail='Confirma enviando {"confirm": "DELETE"}',
        )
    db.delete(db.query(Workspace).filter(Workspace.id == workspace_id).first())
    audit_event(db, workspace_id, user.id, "workspace.deleted", entity="workspace",
                entity_id=workspace_id)
    db.commit()
    return {"ok": True}
