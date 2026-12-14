"""Configuración de Nube.

Todo lo que pueda variar entre entornos se resuelve por variables de entorno.
El valor por defecto (SQLite local) existe para que el proyecto se pueda
probar sin crear ninguna cuenta ni pagar nada.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]

# En local: sqlite:///./nube.db. En producción se define la URL de Postgres
# que entrega el proveedor elegido (por ejemplo, la del plan gratuito).
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'nube.db'}")

# Origenes permitidos a llamar a la API (coma separados). Con token en header
# el CORS no es una barrera de seguridad, pero conviene limitarlo en producción.
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]

# Duración de las sesiones y de los invitaciones.
SESSION_TTL_DAYS = int(os.getenv("SESSION_TTL_DAYS", "30"))
INVITE_TTL_DAYS = int(os.getenv("INVITE_TTL_DAYS", "7"))

# Si se define, el token de sesión se expira a los segundos indicados desde
# la última actividad. Por defecto no se expira por inactividad.
IDLE_TIMEOUT_MINUTES = int(os.getenv("IDLE_TIMEOUT_MINUTES", "0") or "0")

# Hash de contraseñas (PBKDF2-SHA256). 250.000 iteraciones es un buen
# equilibrio entre seguridad y latencia en hardware modesto.
PASSWORD_ITERATIONS = 250_000
