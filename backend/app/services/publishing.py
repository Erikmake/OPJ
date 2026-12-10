"""Aprobación, programación y publicación idempotente."""
from __future__ import annotations

import logging
import secrets
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings, publishing_config
from app.database.models import Account, Clip, OAuthCredential, Publication, PublishingJob, Script
from app.integrations import get_publisher
from app.integrations.base import PublishRequest, PublishResult
from app.services import audit, compliance, crypto, notifier
from app.services.queue import enqueue
from app.services.scheduler import suggest_slots
from app.services.storage import get_storage

log = logging.getLogger(__name__)

# Estados en los que una publicación sigue pendiente (no se borra el video ni se marca el clip como publicado)
PENDING_STATES = ["waiting", "in_progress", "submitted", "ready"]


class PublishingError(RuntimeError):
    pass


class ComplianceError(PublishingError):
    """El revisor de cumplimiento encontró un bloqueo y no se dio un motivo para seguir."""

    def __init__(self, findings: list[compliance.Finding]):
        self.findings = findings
        super().__init__("Revisor de cumplimiento: " + " | ".join(f.message for f in compliance.blocking(findings)))


# Sin letras ni números que se confundan al escribirlos (0/O, 1/I/L)
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_tracking_code(db: Session, length: int = 5) -> str:
    while True:
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(length))
        if db.scalar(select(PublishingJob.id).where(PublishingJob.tracking_code == code)) is None:
            return code


def latest_script(db: Session, clip_id: uuid.UUID, platform: str) -> Script | None:
    return db.scalar(select(Script).where(Script.clip_id == clip_id, Script.platform == platform)
                     .order_by(Script.version.desc()))


def edit_script(db: Session, clip: Clip, platform: str, *, title: str | None = None,
                description: str | None = None, hashtags: list[str] | None = None) -> Script:
    """Cada edición crea una versión nueva (se conserva lo que propuso el director)."""
    cur = latest_script(db, clip.id, platform)
    new = Script(clip_id=clip.id, platform=platform, version=(cur.version + 1) if cur else 1,
                 title=title if title is not None else (cur.title if cur else ""),
                 description=description if description is not None else (cur.description if cur else ""),
                 hashtags=hashtags if hashtags is not None else (cur.hashtags if cur else []),
                 spoken_script=cur.spoken_script if cur else clip.selected_text, edited_by_human=True)
    db.add(new)
    db.flush()
    audit.log(db, "script_edited", "clip", clip.id, {"platform": platform, "version": new.version})
    return new


def approve_clip(db: Session, clip: Clip, account_ids: list[uuid.UUID],
                 scheduled_at: datetime | None = None, override_reason: str | None = None) -> list[PublishingJob]:
    """Aprueba el clip para esas cuentas, después de pasar por el revisor de cumplimiento.

    Un bloqueo detiene la aprobación salvo que la persona escriba un motivo (`override_reason`), que queda en
    auditoría. Las advertencias no detienen: quedan en `clip.qc_report["compliance"]` y en auditoría.
    """
    if clip.status not in ("pending_review", "approved"):
        raise PublishingError(f"El clip está en estado '{clip.status}' y no puede aprobarse")
    accounts = []
    for account_id in dict.fromkeys(account_ids):
        account = db.get(Account, account_id)
        if account is None or not account.enabled:
            raise PublishingError(f"Cuenta {account_id} inexistente o deshabilitada")
        accounts.append(account)
    findings = compliance.review(db, clip, accounts)
    blocks = compliance.blocking(findings)
    if blocks and not (override_reason and override_reason.strip()):
        audit.log(db, "compliance_blocked", "clip", clip.id, {"findings": [f.as_dict() for f in blocks]})
        raise ComplianceError(findings)
    clip.qc_report = {**(clip.qc_report or {}), "compliance": [f.as_dict() for f in findings]}
    if findings:
        audit.log(db, "compliance_override" if blocks else "compliance_warnings", "clip", clip.id,
                  {"findings": [f.as_dict() for f in findings], "reason": override_reason if blocks else None})
    jobs = []
    for account in accounts:
        key = f"clip:{clip.id}:account:{account.id}"
        job = db.scalar(select(PublishingJob).where(PublishingJob.idempotency_key == key))
        if job and job.publishing_status in ("published", "in_progress", "submitted", "ready"):
            jobs.append(job)  # ya publicado o en curso: nunca se duplica
            continue
        when = scheduled_at or (suggest_slots(db, account, 1) or [datetime.now(timezone.utc) + timedelta(hours=1)])[0]
        script = latest_script(db, clip.id, account.platform)
        privacy = publishing_config().get("tiktok", {}).get("default_privacy_level") if account.platform == "tiktok" else None
        if job is None:
            job = PublishingJob(clip_id=clip.id, account_id=account.id, idempotency_key=key, scheduled_at=when,
                                tracking_code=new_tracking_code(db))
            db.add(job)
        job.scheduled_at = when
        job.script_id = script.id if script else None
        job.approval_status = "approved"
        job.approved_at = datetime.now(timezone.utc)
        job.publishing_status = "waiting"
        job.privacy_level = privacy
        job.error_message = None
        db.flush()
        audit.log(db, "clip_approved", "publishing_job", job.id,
                  {"clip_id": str(clip.id), "account": account.account_name, "scheduled_at": when.isoformat()})
        jobs.append(job)
    clip.status = "approved"
    return jobs


def reject_clip(db: Session, clip: Clip, reason: str | None = None) -> None:
    for job in db.scalars(select(PublishingJob).where(PublishingJob.clip_id == clip.id,
                                                       PublishingJob.publishing_status.in_(["waiting", "ready"]))):
        job.publishing_status, job.approval_status = "cancelled", "rejected"
    clip.status = "rejected"
    audit.log(db, "clip_rejected", "clip", clip.id, {"reason": reason})


def reschedule(db: Session, job: PublishingJob, when: datetime) -> PublishingJob:
    if job.publishing_status not in ("waiting", "ready"):
        raise PublishingError("Solo se pueden reprogramar publicaciones en espera")
    job.scheduled_at = when
    job.publishing_status = "waiting"  # una publicación asistida pospuesta vuelve a avisar a la nueva hora
    job.notified_at = None
    audit.log(db, "job_rescheduled", "publishing_job", job.id, {"scheduled_at": when.isoformat()})
    return job


def _account_token(db: Session, account: Account) -> str | None:
    cred = db.scalar(select(OAuthCredential).where(OAuthCredential.account_id == account.id)
                     .order_by(OAuthCredential.updated_at.desc()))
    return crypto.decrypt(cred.encrypted_access_token) if cred else None


def _claim(db: Session, job_id: uuid.UUID) -> bool:
    """Compare-and-set: solo un trabajador puede tomar la publicación."""
    res = db.execute(update(PublishingJob)
                     .where(PublishingJob.id == job_id, PublishingJob.publishing_status == "waiting")
                     .values(publishing_status="in_progress", locked_at=datetime.now(timezone.utc)))
    db.commit()
    return res.rowcount == 1


def _finish(db: Session, job: PublishingJob, account: Account, clip: Clip, res: PublishResult, simulated: bool,
            manual: bool = False) -> Publication:
    pub = db.scalar(select(Publication).where(Publication.publishing_job_id == job.id))
    if pub is None:
        pub = Publication(publishing_job_id=job.id, account_id=account.id, clip_id=clip.id, platform=account.platform,
                          platform_post_id=res.platform_post_id, published_url=res.url,
                          published_at=datetime.now(timezone.utc), simulated=simulated, manual=manual)
        db.add(pub)
        db.flush()
    job.publishing_status = "published"
    job.error_message = None
    pending = db.scalar(select(PublishingJob).where(
        PublishingJob.clip_id == clip.id, PublishingJob.publishing_status.in_(PENDING_STATES)))
    if pending is None:
        clip.status = "published"
    # Publicación manual sin API: las métricas se ingresan a mano (en modo simulado se generan de prueba)
    if not manual or get_settings().publishing_mode == "simulated":
        for checkpoint, hours in publishing_config().get("metrics_checkpoints", {}).items():
            enqueue(db, "collect_metrics", {"publication_id": str(pub.id), "checkpoint": checkpoint},
                    dedupe_key=f"metrics:{pub.id}:{checkpoint}",
                    run_after=pub.published_at + timedelta(hours=int(hours)))
    audit.log(db, "published", "publication", pub.id,
              {"platform": account.platform, "account": account.account_name, "simulated": simulated,
               "manual": manual, "url": res.url})
    return pub


def publish_job(db: Session, job_id: uuid.UUID) -> PublishingJob:
    if not _claim(db, job_id):
        return db.get(PublishingJob, job_id)
    job = db.get(PublishingJob, job_id)
    account, clip = db.get(Account, job.account_id), db.get(Clip, job.clip_id)
    if account.publish_method == "assisted":
        return _make_ready(db, job, account, clip)
    publisher = get_publisher(account.platform)
    max_attempts = int(publishing_config().get("retries", {}).get("max_attempts", 4))
    try:
        token = None if publisher.simulated else _account_token(db, account)
        if job.platform_publish_id:
            # Un intento anterior ya entregó el video: se consulta el estado, nunca se vuelve a subir
            res = publisher.check_status(token, job.platform_publish_id)
        else:
            if not clip.storage_key or not get_storage().exists(clip.storage_key):
                raise PublishingError("El archivo del clip ya no está disponible")
            script = db.get(Script, job.script_id) if job.script_id else latest_script(db, clip.id, account.platform)
            with tempfile.TemporaryDirectory() as tmp:
                local = None
                if not publisher.simulated:
                    local = str(get_storage().download_to(clip.storage_key, Path(tmp) / "clip.mp4"))
                req = PublishRequest(
                    idempotency_key=job.idempotency_key, video_url=get_storage().presign_get(clip.storage_key, 6 * 3600),
                    video_path=local, title=script.title if script else "", description=script.description if script else "",
                    hashtags=list(script.hashtags or []) if script else [], privacy_level=job.privacy_level)
                res = publisher.publish(token, req)
            if res.publish_id:
                job.platform_publish_id = res.publish_id
                db.commit()
        if res.status == "published":
            _finish(db, job, account, clip, res, publisher.simulated)
        elif res.status == "processing":
            job.publishing_status = "submitted"
            enqueue(db, "check_publication", {"job_id": str(job.id)}, run_after=datetime.now(timezone.utc) + timedelta(minutes=2))
        else:
            raise PublishingError(res.error or "La plataforma rechazó la publicación")
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        job = db.get(PublishingJob, job_id)
        job.retry_count += 1
        job.error_message = str(exc)[:2000]
        if job.retry_count >= max_attempts or isinstance(exc, NotImplementedError):
            job.publishing_status = "failed"
        else:
            job.publishing_status = "waiting"
            job.scheduled_at = datetime.now(timezone.utc) + timedelta(minutes=5 * 2 ** job.retry_count)
        audit.log(db, "publish_failed", "publishing_job", job.id, {"error": job.error_message[:300]})
    db.commit()
    return job


def check_publication(db: Session, payload: dict) -> None:
    job = db.get(PublishingJob, uuid.UUID(payload["job_id"]))
    if job is None or job.publishing_status != "submitted":
        return
    job.publishing_status = "waiting"
    db.commit()
    publish_job(db, job.id)


def run_due_publications(db: Session, now: datetime | None = None) -> list[PublishingJob]:
    now = now or datetime.now(timezone.utc)
    due = db.scalars(select(PublishingJob.id).where(
        PublishingJob.approval_status == "approved", PublishingJob.publishing_status == "waiting",
        PublishingJob.scheduled_at <= now)).all()
    return [publish_job(db, jid) for jid in due]


# ----------------------------------------------------------------------------- modo asistido
def caption_for(db: Session, job: PublishingJob, platform: str) -> str:
    script = db.get(Script, job.script_id) if job.script_id else latest_script(db, job.clip_id, platform)
    if script is None:
        return ""
    description = script.description
    cfg = publishing_config()
    if cfg.get("tracking_code_in_caption") and job.tracking_code:
        line = cfg.get("tracking_code_template", "Código {code}").format(code=job.tracking_code)
        description = f"{description}\n\n{line}" if description else line
    return notifier.build_caption(script.title, description, list(script.hashtags or []))


def _make_ready(db: Session, job: PublishingJob, account: Account, clip: Clip) -> PublishingJob:
    """Llegó la hora: el video queda listo para que la persona lo publique desde la app oficial."""
    job.publishing_status = "ready"
    job.error_message = None
    db.commit()
    try:
        provider = notifier.notify_ready(platform=account.platform, account_name=account.account_name,
                                         caption=caption_for(db, job, account.platform),
                                         video_key=clip.storage_key, job_id=str(job.id),
                                         tracking_code=job.tracking_code)
        job.notified_at = datetime.now(timezone.utc)
        audit.log(db, "assisted_ready", "publishing_job", job.id, {"notified_by": provider})
    except notifier.NotifyError as exc:
        # El aviso falló, pero el video sigue disponible en el panel (pestaña Publicar)
        job.error_message = str(exc)[:500]
        audit.log(db, "notify_failed", "publishing_job", job.id, {"error": str(exc)[:300]})
    db.commit()
    return job


def confirm_manual(db: Session, job: PublishingJob, url: str | None = None) -> Publication:
    """La persona confirma que ya publicó el video desde la app de TikTok/Instagram."""
    if job.publishing_status == "published":
        pub = db.scalar(select(Publication).where(Publication.publishing_job_id == job.id))
        if pub is not None:
            return pub  # doble clic: no se duplica
    if job.publishing_status not in ("ready", "waiting"):
        raise PublishingError(f"La publicación está en estado '{job.publishing_status}'")
    account, clip = db.get(Account, job.account_id), db.get(Clip, job.clip_id)
    res = PublishResult("published", platform_post_id=None, url=(url or "").strip() or None)
    pub = _finish(db, job, account, clip, res, simulated=False, manual=True)
    return pub
