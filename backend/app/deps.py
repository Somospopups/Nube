"""Dependencias compartidas por las rutas: sesión, pertenencia y auditoría."""
from datetime import datetime, timedelta

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from .config import IDLE_TIMEOUT_MINUTES
from .db import get_db
from .models import AuditLog, Membership, Session as SessionRow, User
from .security import hash_token, new_token, session_expiry


def _now() -> datetime:
    return datetime.utcnow()


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Falta el token de sesión")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Token inválido")
    session = (
        db.query(SessionRow)
        .filter(
            SessionRow.token_hash == hash_token(token),
            SessionRow.expires_at > _now(),
        )
        .first()
    )
    if session is None:
        raise HTTPException(status_code=401, detail="Sesión vencida o inexistente")
    if IDLE_TIMEOUT_MINUTES > 0:
        if session.last_seen_at < _now() - timedelta(minutes=IDLE_TIMEOUT_MINUTES):
            db.delete(session)
            db.commit()
            raise HTTPException(status_code=401, detail="Sesión inactiva")
        session.last_seen_at = _now()
        db.commit()
    return session.user


def membership_for(db: Session, workspace_id: int, user_id: int) -> Membership | None:
    return (
        db.query(Membership)
        .filter(Membership.workspace_id == workspace_id, Membership.user_id == user_id)
        .first()
    )


def require_membership(workspace_id: int, user: User, db: Session) -> Membership:
    membership = membership_for(db, workspace_id, user.id)
    if membership is None:
        raise HTTPException(
            status_code=403,
            detail="No perteneces a este espacio de trabajo",
        )
    return membership


def workspace_id_from_header(request: Request) -> int:
    raw = request.headers.get("X-Workspace-Id")
    if not raw:
        raise HTTPException(
            status_code=400,
            detail="Falta el header X-Workspace-Id para operar sobre un espacio",
        )
    try:
        return int(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="X-Workspace-Id no es válido")


def audit_event(
    db: Session,
    workspace_id: int | None,
    actor_id: int | None,
    action: str,
    entity: str | None = None,
    entity_id: int | None = None,
    detail: list | dict | None = None,
) -> None:
    db.add(
        AuditLog(
            workspace_id=workspace_id,
            actor_id=actor_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            detail=detail,
        )
    )


def issue_session(db: Session, user_id: int) -> str:
    token = new_token()
    db.add(
        SessionRow(
            user_id=user_id,
            token_hash=hash_token(token),
            created_at=_now(),
            last_seen_at=_now(),
            expires_at=session_expiry(),
        )
    )
    db.commit()
    return token


def validate_credentials(email: str, password: str, full_name: str) -> None:
    if "@" not in email or len(email) < 5:
        raise HTTPException(status_code=400, detail="El correo electrónico no es válido")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 8 caracteres")
    if len(full_name.strip()) < 2:
        raise HTTPException(status_code=400, detail="Indica tu nombre")


def serialize_membership(membership: Membership) -> dict:
    return {
        "workspace_id": membership.workspace_id,
        "role": membership.role,
        "created_at": membership.created_at.isoformat() + "Z",
    }
