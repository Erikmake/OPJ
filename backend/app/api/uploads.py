"""Carga de grabaciones: URL firmada directa a R2 (el video no pasa por el servidor)."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Admin, get_db
from app.api.serializers import recording_out
from app.config import get_settings
from app.database.models import Recording
from app.services import audit
from app.services.queue import enqueue
from app.services.storage import LocalStorage, get_storage

router = APIRouter(prefix="/api/uploads", tags=["uploads"], dependencies=[Admin])

ALLOWED = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}


class FileIn(BaseModel):
    filename: str
    content_type: str = "video/mp4"


class PresignIn(BaseModel):
    files: list[FileIn]


class CompleteIn(BaseModel):
    recording_ids: list[uuid.UUID]


def _new_recording(db: Session, filename: str) -> Recording:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"Formato no permitido: {ext}. Usa {', '.join(sorted(ALLOWED))}")
    rec = Recording(original_filename=Path(filename).name[:500])
    db.add(rec)
    db.flush()
    rec.storage_key = f"originals/{rec.upload_date:%Y/%m/%d}/{rec.id}{ext}"
    return rec


def _queue(db: Session, rec: Recording) -> None:
    rec.status = "uploaded"
    enqueue(db, "process_recording", {"recording_id": str(rec.id)}, dedupe_key=f"process:{rec.id}:1")
    audit.log(db, "recording_uploaded", "recording", rec.id, {"filename": rec.original_filename})


@router.post("/presign")
def presign(body: PresignIn, db: Session = Depends(get_db)) -> list[dict]:
    if not body.files:
        raise HTTPException(400, "Sin archivos")
    out = []
    for f in body.files:
        rec = _new_recording(db, f.filename)
        url = get_storage().presign_put(rec.storage_key, f.content_type, expires=6 * 3600)
        out.append({"recording_id": str(rec.id), "storage_key": rec.storage_key, "upload_url": url,
                    "method": "PUT", "headers": {"Content-Type": f.content_type}})
    db.commit()
    return out


@router.post("/complete")
def complete(body: CompleteIn, db: Session = Depends(get_db)) -> list[dict]:
    out = []
    for rid in body.recording_ids:
        rec = db.get(Recording, rid)
        if rec is None:
            raise HTTPException(404, f"Grabación {rid} no existe")
        if rec.status == "awaiting_upload":
            size = get_storage().size(rec.storage_key)
            if not size:
                raise HTTPException(409, f"El archivo de {rec.original_filename} aún no está en el almacenamiento")
            rec.file_size = size
            _queue(db, rec)
        out.append(recording_out(rec))
    db.commit()
    return out


@router.post("/direct")
def direct_upload(files: list[UploadFile] = File(...), db: Session = Depends(get_db)) -> list[dict]:
    """Solo desarrollo (almacenamiento local): sube varios archivos en una sola solicitud."""
    storage = get_storage()
    if get_settings().storage_backend != "local" or not isinstance(storage, LocalStorage):
        raise HTTPException(400, "En producción usa /presign + /complete")
    out = []
    for f in files:
        rec = _new_recording(db, f.filename or "video.mp4")
        rec.file_size = storage.put_bytes_stream(rec.storage_key, f.file)
        _queue(db, rec)
        out.append(recording_out(rec))
    db.commit()
    return out
