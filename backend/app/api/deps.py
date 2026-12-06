"""Dependencias comunes: sesión de base de datos y autenticación del administrador."""
from __future__ import annotations

import hmac

from fastapi import Depends, Header, HTTPException, status

from app.config import get_settings
from app.database.session import get_db  # noqa: F401  (reexportado)


def require_admin(authorization: str | None = Header(default=None)) -> None:
    expected = get_settings().api_admin_token
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token de administrador inválido")


Admin = Depends(require_admin)
