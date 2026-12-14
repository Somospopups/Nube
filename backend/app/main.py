"""API de Nube.

Endpoints públicos:
  GET  /api/health
  GET  /api/capabilities
  POST /api/process        (análisis de texto; no guarda nada)
  POST /api/auth/register
  POST /api/auth/login
  POST /api/auth/logout
  GET  /api/auth/me
  GET  /api/workspaces
  POST /api/workspaces
  ...
  GET  /api/patients
  POST /api/patients
  GET  /api/notes
  POST /api/notes
  GET  /api/notes/{id}
  PATCH /api/notes/{id}
  DELETE /api/notes/{id}
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import ALLOWED_ORIGINS
from .db import init_db
from . import auth as auth_routes
from . import notes as notes_routes

VERSION = "0.1.0"

app = FastAPI(
    title="Nube",
    description="Agente de voz y expediente para consultorios dentales.",
    version=VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

init_db()
app.include_router(auth_routes.router)
app.include_router(notes_routes.router)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "nube", "version": VERSION}


@app.get("/api/capabilities")
def capabilities() -> dict:
    """Qué puede y qué no puede hacer esta instancia.

    Sirve para que la interfaz no prometa funciones que no están activas
    (en el plan gratuito no hay envío de correo ni WhatsApp).
    """
    return {
        "engine": "local",
        "external_services": False,
        "features": {
            "transcripcion": False,
            "envio_whatsapp": False,
            "envio_correo": False,
            "notificaciones": False,
        },
        "limits": {
            "database": "gestionada por el proveedor indicado en DATABASE_URL",
            "users": "sin límite definido en la aplicación",
        },
    }
