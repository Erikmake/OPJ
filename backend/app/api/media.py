"""Servidor de archivos del almacenamiento local (solo desarrollo), con URLs firmadas y vencimiento."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.services.storage import LocalStorage, get_storage, verify_local_signature

router = APIRouter(prefix="/api/media", tags=["media"])


def _local(key: str, method: str, exp: int, sig: str) -> LocalStorage:
    storage = get_storage()
    if not isinstance(storage, LocalStorage):
        raise HTTPException(404)
    if not verify_local_signature(method, key, exp, sig):
        raise HTTPException(403, "Firma inválida o vencida")
    return storage


@router.get("/{key:path}")
def get_media(key: str, exp: int, sig: str):
    storage = _local(key, "GET", exp, sig)
    path = storage.path_for(key)
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


@router.put("/{key:path}")
async def put_media(key: str, exp: int, sig: str, request: Request) -> dict:
    storage = _local(key, "PUT", exp, sig)
    path = storage.path_for(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with path.open("wb") as fh:
        async for chunk in request.stream():
            fh.write(chunk)
            size += len(chunk)
    return {"stored": key, "size": size}
