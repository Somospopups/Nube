"""Pacientes, notas y el motor de análisis (texto -> borrador estructurado)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .deps import (
    audit_event,
    get_current_user,
    require_membership,
    workspace_id_from_header,
)
from .models import Note, Patient, Workspace
from .reasoning import analyze

router = APIRouter(prefix="/api")


def _workspace(request: Request, user, db: Session) -> tuple[int, Workspace]:
    workspace_id = workspace_id_from_header(request)
    require_membership(workspace_id, user, db)
    workspace = db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if workspace is None:
        raise HTTPException(status_code=404, detail="Espacio no encontrado")
    return workspace_id, workspace


def _note_payload(note: Note) -> dict:
    return {
        "id": note.id,
        "patient_id": note.patient_id,
        "title": note.title,
        "summary": note.summary,
        "cleaned_text": note.cleaned_text,
        "priority": note.priority,
        "tags": note.tags or [],
        "commands": note.commands or [],
        "created_by": note.created_by,
        "created_at": note.created_at.isoformat() + "Z",
        "updated_at": note.updated_at.isoformat() + "Z",
    }


def _patient_payload(patient: Patient) -> dict:
    return {
        "id": patient.id,
        "first_name": patient.first_name,
        "last_name": patient.last_name,
        "phone": patient.phone,
        "notes": patient.notes,
    }


@router.get("/patients")
def list_patients(
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list:
    workspace_id, _ = _workspace(request, user, db)
    rows = (
        db.query(Patient)
        .filter(Patient.workspace_id == workspace_id)
        .order_by(Patient.last_name, Patient.first_name)
        .all()
    )
    return [_patient_payload(row) for row in rows]


@router.post("/patients")
def create_patient(
    payload: dict,
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspace_id, _ = _workspace(request, user, db)
    first_name = str(payload.get("first_name", "")).strip()
    last_name = str(payload.get("last_name", "")).strip()
    if not first_name or not last_name:
        raise HTTPException(status_code=400, detail="Indica nombre y apellido")
    patient = Patient(
        workspace_id=workspace_id,
        first_name=first_name,
        last_name=last_name,
        phone=payload.get("phone"),
        notes=payload.get("notes"),
    )
    db.add(patient)
    db.flush()
    audit_event(db, workspace_id, user.id, "patient.created", entity="patient", entity_id=patient.id)
    db.commit()
    return _patient_payload(patient)


@router.patch("/patients/{patient_id}")
def update_patient(
    patient_id: int,
    payload: dict,
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspace_id, _ = _workspace(request, user, db)
    patient = (
        db.query(Patient)
        .filter(Patient.id == patient_id, Patient.workspace_id == workspace_id)
        .first()
    )
    if patient is None:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")
    for field in ("first_name", "last_name", "phone", "notes"):
        if field in payload:
            setattr(patient, field, payload[field])
    audit_event(db, workspace_id, user.id, "patient.updated", entity="patient", entity_id=patient.id)
    db.commit()
    return _patient_payload(patient)


@router.delete("/patients/{patient_id}")
def delete_patient(
    patient_id: int,
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspace_id, _ = _workspace(request, user, db)
    patient = (
        db.query(Patient)
        .filter(Patient.id == patient_id, Patient.workspace_id == workspace_id)
        .first()
    )
    if patient is None:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")
    db.delete(patient)
    audit_event(db, workspace_id, user.id, "patient.deleted", entity="patient", entity_id=patient_id)
    db.commit()
    return {"ok": True}


@router.get("/notes")
def list_notes(
    request: Request,
    q: str | None = None,
    priority: str | None = None,
    patient_id: int | None = None,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list:
    workspace_id, _ = _workspace(request, user, db)
    query = db.query(Note).filter(Note.workspace_id == workspace_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            (Note.title.like(like)) | (Note.summary.like(like)) | (Note.cleaned_text.like(like))
        )
    if priority:
        query = query.filter(Note.priority == priority)
    if patient_id is not None:
        query = query.filter(Note.patient_id == patient_id)
    rows = query.order_by(Note.created_at.desc()).all()
    return [_note_payload(row) for row in rows]


@router.post("/notes")
def create_note(
    payload: dict,
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspace_id, _ = _workspace(request, user, db)
    cleaned_text = str(payload.get("cleaned_text", "")).strip()
    title = str(payload.get("title", "")).strip()
    if not title and cleaned_text:
        title = cleaned_text[:90].rstrip()
    if not title:
        raise HTTPException(status_code=400, detail="La nota necesita un título")
    patient_id = payload.get("patient_id")
    if patient_id is not None:
        patient = db.query(Patient).filter(
            Patient.id == int(patient_id), Patient.workspace_id == workspace_id
        ).first()
        if patient is None:
            raise HTTPException(status_code=404, detail="Paciente no encontrado en este espacio")
    note = Note(
        workspace_id=workspace_id,
        patient_id=patient_id,
        title=title,
        summary=str(payload.get("summary", "")),
        cleaned_text=cleaned_text,
        priority=str(payload.get("priority", "normal")),
        tags=payload.get("tags") or [],
        commands=payload.get("commands") or [],
        created_by=user.id,
    )
    db.add(note)
    db.flush()
    audit_event(
        db,
        workspace_id,
        user.id,
        "note.created",
        entity="note",
        entity_id=note.id,
        detail={"patient_id": patient_id, "commands": len(note.commands or [])},
    )
    db.commit()
    return _note_payload(note)


@router.get("/notes/{note_id}")
def get_note(
    note_id: int,
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspace_id, _ = _workspace(request, user, db)
    note = (
        db.query(Note)
        .filter(Note.id == note_id, Note.workspace_id == workspace_id)
        .first()
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Nota no encontrada")
    return _note_payload(note)


@router.patch("/notes/{note_id}")
def update_note(
    note_id: int,
    payload: dict,
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspace_id, _ = _workspace(request, user, db)
    note = (
        db.query(Note)
        .filter(Note.id == note_id, Note.workspace_id == workspace_id)
        .first()
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Nota no encontrada")
    for field in ("title", "summary", "cleaned_text", "priority", "tags", "commands"):
        if field in payload:
            value = payload[field]
            if field == "tags" and value is None:
                value = []
            if field == "commands" and value is None:
                value = []
            setattr(note, field, value)
    patient_id = payload.get("patient_id")
    if patient_id is not None:
        patient = db.query(Patient).filter(
            Patient.id == int(patient_id), Patient.workspace_id == workspace_id
        ).first()
        if patient is None:
            raise HTTPException(status_code=404, detail="Paciente no encontrado en este espacio")
        note.patient_id = patient_id
    audit_event(db, workspace_id, user.id, "note.updated", entity="note", entity_id=note.id)
    db.commit()
    return _note_payload(note)


@router.delete("/notes/{note_id}")
def delete_note(
    note_id: int,
    request: Request,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    workspace_id, _ = _workspace(request, user, db)
    membership = require_membership(workspace_id, user, db)
    if membership.role == "assistant":
        raise HTTPException(status_code=403, detail="Un asistente no puede borrar notas")
    note = (
        db.query(Note)
        .filter(Note.id == note_id, Note.workspace_id == workspace_id)
        .first()
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Nota no encontrada")
    db.delete(note)
    audit_event(db, workspace_id, user.id, "note.deleted", entity="note", entity_id=note_id)
    db.commit()
    return {"ok": True}


@router.post("/process")
def process_text(
    payload: dict,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Analiza texto y devuelve un borrador. No guarda nada.

    La ruta no exige espacio de trabajo porque el borrador todavía no
    pertenece a ninguna clínica; al guardar la nota, el header
    X-Workspace-Id fija el espacio destino.
    """
    text = str(payload.get("text", "")).strip()
    if not text:
        raise HTTPException(status_code=400, detail="Escribe o dicta el texto a analizar")
    try:
        return analyze(text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
