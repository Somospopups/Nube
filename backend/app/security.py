"""Hash de contraseñas y tokens.

Se usa PBKDF2-SHA256 con salt aleatorio por usuario (stdlib, sin dependencias
nuevas) y comparación en tiempo constante. Los tokens de sesión se guardan
únicamente como SHA-256, de modo que una fila filtrada no permite entrar.
"""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta

from .config import PASSWORD_ITERATIONS, SESSION_TTL_DAYS


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
        return hmac.compare_digest(candidate, expected)
    except (ValueError, TypeError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def session_expiry() -> datetime:
    return datetime.utcnow() + timedelta(days=SESSION_TTL_DAYS)


def invite_expiry() -> datetime:
    return datetime.utcnow() + timedelta(days=7)
