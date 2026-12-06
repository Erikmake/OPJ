"""Cifrado de tokens OAuth con Fernet (AES-128-CBC + HMAC). La clave solo vive en el servidor."""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class CryptoError(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = get_settings().token_encryption_key
    if not key:
        raise CryptoError("Falta TOKEN_ENCRYPTION_KEY en las variables de entorno del servidor")
    return Fernet(key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise CryptoError("Token cifrado inválido o clave incorrecta") from exc
