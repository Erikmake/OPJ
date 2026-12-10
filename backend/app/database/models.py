"""Modelo de datos de VideoBrain (PostgreSQL en Supabase; SQLite solo para pruebas)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# --------------------------------------------------------------------------- cuentas
class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[uuid.UUID] = pk()
    platform: Mapped[str] = mapped_column(String(32), index=True)  # tiktok | instagram
    account_name: Mapped[str] = mapped_column(String(200))
    platform_account_id: Mapped[str | None] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Publicación automática sin aprobación: desactivada salvo habilitación explícita
    auto_publish_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # assisted: el sistema deja todo listo y avisa; la persona publica desde la app oficial y confirma.
    # api: publicación por API oficial (requiere app aprobada por la plataforma).
    publish_method: Mapped[str] = mapped_column(String(16), default="assisted", server_default="assisted")
    timezone: Mapped[str] = mapped_column(String(64), default="America/Santiago")
    created_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("platform", "platform_account_id", name="uq_account_platform_id"),)


class OAuthCredential(Base):
    __tablename__ = "oauth_credentials"
    id: Mapped[uuid.UUID] = pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    encrypted_access_token: Mapped[str] = mapped_column(Text)
    encrypted_refresh_token: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scopes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# --------------------------------------------------------------------------- material
class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[uuid.UUID] = pk()
    original_filename: Mapped[str] = mapped_column(String(500))
    storage_key: Mapped[str | None] = mapped_column(String(500))
    duration: Mapped[float | None] = mapped_column(Float)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    upload_date: Mapped[datetime] = created()
    # awaiting_upload | uploaded | processing | processed | failed | no_content
    status: Mapped[str] = mapped_column(String(32), default="awaiting_upload", index=True)
    error_message: Mapped[str | None] = mapped_column(Text)
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    file_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    transcripts: Mapped[list[Transcript]] = relationship(back_populates="recording")
    clips: Mapped[list[Clip]] = relationship(back_populates="recording")


class Transcript(Base):
    __tablename__ = "transcripts"
    id: Mapped[uuid.UUID] = pk()
    recording_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    full_text: Mapped[str] = mapped_column(Text)
    segments_json: Mapped[Any] = mapped_column(JSONType)
    language: Mapped[str] = mapped_column(String(8), default="es")
    provider: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created()
    recording: Mapped[Recording] = relationship(back_populates="transcripts")


class CreativeBrief(Base):
    __tablename__ = "creative_briefs"
    id: Mapped[uuid.UUID] = pk()
    recording_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    director: Mapped[str] = mapped_column(String(64), index=True)
    subject: Mapped[str | None] = mapped_column(Text)
    central_idea: Mapped[str | None] = mapped_column(Text)
    target_audience: Mapped[str | None] = mapped_column(Text)
    hook: Mapped[str | None] = mapped_column(Text)
    editorial_decision: Mapped[str | None] = mapped_column(Text)
    reasoning: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(String(64))
    prompt_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("prompt_versions.id"))
    created_at: Mapped[datetime] = created()


class Clip(Base):
    __tablename__ = "clips"
    id: Mapped[uuid.UUID] = pk()
    recording_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    transcript_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transcripts.id"))
    brief_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("creative_briefs.id"))
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    duration: Mapped[float | None] = mapped_column(Float)  # duración final tras quitar silencios
    selected_text: Mapped[str] = mapped_column(Text)
    hook: Mapped[str | None] = mapped_column(Text)
    topic: Mapped[str | None] = mapped_column(String(200))
    hook_type: Mapped[str | None] = mapped_column(String(64))
    narrative_structure: Mapped[str | None] = mapped_column(String(64))
    director: Mapped[str | None] = mapped_column(String(64), index=True)
    editing_style: Mapped[str | None] = mapped_column(String(64))
    # Ficha del guionista que dio origen al clip (para saber qué temas e historias funcionan)
    script_card_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("script_cards.id", ondelete="SET NULL", name="fk_clips_script_card_id"), index=True)
    storage_key: Mapped[str | None] = mapped_column(String(500))
    thumbnail_key: Mapped[str | None] = mapped_column(String(500))
    qc_report: Mapped[Any | None] = mapped_column(JSONType)
    # proposed | rendering | render_failed | qc_failed | pending_review | approved | rejected | published
    status: Mapped[str] = mapped_column(String(32), default="proposed", index=True)
    file_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()

    recording: Mapped[Recording] = relationship(back_populates="clips")
    scripts: Mapped[list[Script]] = relationship(back_populates="clip", order_by="Script.version")


class Script(Base):
    """Texto de publicación (título, descripción, hashtags) por plataforma y versión."""

    __tablename__ = "scripts"
    id: Mapped[uuid.UUID] = pk()
    clip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[Any] = mapped_column(JSONType, default=list)
    spoken_script: Mapped[str | None] = mapped_column(Text)
    platform: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(Integer, default=1)
    edited_by_human: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = created()
    clip: Mapped[Clip] = relationship(back_populates="scripts")
    __table_args__ = (UniqueConstraint("clip_id", "platform", "version", name="uq_script_version"),)


# --------------------------------------------------------------------------- publicación
class PublishingJob(Base):
    __tablename__ = "publishing_jobs"
    id: Mapped[uuid.UUID] = pk()
    clip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    script_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scripts.id"))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # pending | approved | rejected
    approval_status: Mapped[str] = mapped_column(String(32), default="pending")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # waiting | in_progress | submitted | ready (asistido: esperando que la persona publique) |
    # published | failed | cancelled
    publishing_status: Mapped[str] = mapped_column(String(32), default="waiting", index=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Clave de idempotencia interna: un clip se publica como máximo una vez por cuenta
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    platform_publish_id: Mapped[str | None] = mapped_column(String(200))  # id de proceso en la plataforma
    privacy_level: Mapped[str | None] = mapped_column(String(64))
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    # Código corto por publicación (p. ej. «L7K2Q»): la persona lo escribe por WhatsApp y así se sabe
    # de qué video vino cada consulta.
    tracking_code: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("tracking_code", name="uq_publishing_jobs_tracking_code"),)


class Publication(Base):
    __tablename__ = "publications"
    id: Mapped[uuid.UUID] = pk()
    publishing_job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publishing_jobs.id"), unique=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    clip_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clips.id"), index=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    platform_post_id: Mapped[str | None] = mapped_column(String(200), index=True)
    published_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    # True si la publicó una persona en modo asistido (no por API)
    manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    status: Mapped[str] = mapped_column(String(32), default="published")


class MetricSnapshot(Base):
    """Cada medición es una observación independiente: nunca se sobrescribe."""

    __tablename__ = "metric_snapshots"
    id: Mapped[uuid.UUID] = pk()
    publication_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publications.id", ondelete="CASCADE"), index=True)
    checkpoint: Mapped[str | None] = mapped_column(String(16))  # 24h | 72h | 7d | manual
    captured_at: Mapped[datetime] = created()
    views: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(BigInteger)
    comments: Mapped[int | None] = mapped_column(BigInteger)
    shares: Mapped[int | None] = mapped_column(BigInteger)
    saves: Mapped[int | None] = mapped_column(BigInteger)
    reach: Mapped[int | None] = mapped_column(BigInteger)
    impressions: Mapped[int | None] = mapped_column(BigInteger)
    average_watch_time: Mapped[float | None] = mapped_column(Float)
    completion_rate: Mapped[float | None] = mapped_column(Float)
    followers_gained: Mapped[int | None] = mapped_column(BigInteger)
    raw_metrics_json: Mapped[Any | None] = mapped_column(JSONType)
    __table_args__ = (
        UniqueConstraint("publication_id", "checkpoint", name="uq_snapshot_checkpoint"),
        Index("ix_snapshot_captured", "captured_at"),
    )


class AccountIncident(Base):
    """Avisos de la plataforma sobre una cuenta (se anotan a mano: no hay API verificada para esto)."""

    __tablename__ = "account_incidents"
    id: Mapped[uuid.UUID] = pk()
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    # advertencia | video_bajado | restriccion | suspension | alcance_bajo
    kind: Mapped[str] = mapped_column(String(32))
    detail: Mapped[str] = mapped_column(Text, default="")
    clip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clips.id", ondelete="SET NULL"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()


class Lead(Base):
    """Consulta o venta que llegó por WhatsApp (u otro canal) a partir de un video."""

    __tablename__ = "leads"
    id: Mapped[uuid.UUID] = pk()
    publishing_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("publishing_jobs.id", ondelete="SET NULL"),
                                                                index=True)
    clip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clips.id", ondelete="SET NULL"), index=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    tracking_code: Mapped[str | None] = mapped_column(String(16))
    channel: Mapped[str] = mapped_column(String(32), default="whatsapp")
    status: Mapped[str] = mapped_column(String(16), default="consulta")  # consulta | cliente | perdido
    product: Mapped[str | None] = mapped_column(String(64))  # licitacion_pro | cerebro_colectivo | oportunidad_judicial
    amount_clp: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    created_at: Mapped[datetime] = created()


class ScriptCard(Base):
    """Ficha del guionista (antes de grabar). El clip la referencia para medir qué temas e historias rinden."""

    __tablename__ = "script_cards"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(32), unique=True)  # p. ej. G-20261210-07
    session_date: Mapped[str | None] = mapped_column(String(10))  # AAAA-MM-DD de la grabación prevista
    topic: Mapped[str] = mapped_column(String(32), index=True)  # tema de la línea editorial
    hook: Mapped[str] = mapped_column(Text)
    alt_hook: Mapped[str | None] = mapped_column(Text)
    points: Mapped[Any] = mapped_column(JSONType, default=list)
    story_ref: Mapped[str | None] = mapped_column(String(200))  # historia del banco que la respalda
    closing: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="planned")  # planned | recorded | discarded
    created_at: Mapped[datetime] = created()


# --------------------------------------------------------------------------- aprendizaje
class CreativeRule(Base):
    __tablename__ = "creative_rules"
    id: Mapped[uuid.UUID] = pk()
    category: Mapped[str] = mapped_column(String(64), index=True)  # director, duration, hour, ...
    rule: Mapped[str] = mapped_column(Text)
    feature_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    evidence: Mapped[Any | None] = mapped_column(JSONType)
    confidence: Mapped[float | None] = mapped_column(Float)
    sample_size: Mapped[int] = mapped_column(Integer, default=0)
    # observacion_preliminar | patron_repetido | hipotesis_en_evaluacion | regla_validada | descartada
    status: Mapped[str] = mapped_column(String(32), default="observacion_preliminar")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ContentExperiment(Base):
    __tablename__ = "content_experiments"
    id: Mapped[uuid.UUID] = pk()
    experiment_name: Mapped[str] = mapped_column(String(200))
    hypothesis: Mapped[str] = mapped_column(Text)
    variable_tested: Mapped[str] = mapped_column(String(200))
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[Any | None] = mapped_column(JSONType)
    conclusion: Mapped[str | None] = mapped_column(Text)


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    id: Mapped[uuid.UUID] = pk()
    director: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer)
    prompt_content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    change_reason: Mapped[str | None] = mapped_column(Text)
    # active | proposed | retired  (las propuestas del analista requieren aprobación)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("director", "version", name="uq_prompt_version"),)


# --------------------------------------------------------------------------- operación
class ProcessingRun(Base):
    __tablename__ = "processing_runs"
    id: Mapped[uuid.UUID] = pk()
    recording_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    clip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clips.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[datetime] = created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="running")
    error_message: Mapped[str | None] = mapped_column(Text)


class CostEvent(Base):
    __tablename__ = "cost_events"
    id: Mapped[uuid.UUID] = pk()
    recording_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("recordings.id", ondelete="SET NULL"), index=True)
    clip_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("clips.id", ondelete="SET NULL"))
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    service: Mapped[str] = mapped_column(String(64), index=True)
    operation: Mapped[str] = mapped_column(String(64))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(32))
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Job(Base):
    """Cola de trabajos sobre PostgreSQL (FOR UPDATE SKIP LOCKED). Reemplaza a Redis en la etapa 1."""

    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = pk()
    kind: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[Any] = mapped_column(JSONType, default=dict)
    # queued | running | done | failed
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = created()
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = created()
    __table_args__ = (Index("ix_jobs_pick", "status", "run_after"),)


class AuditEvent(Base):
    """Registro de acciones (aprobaciones, publicaciones, borrados). Nunca guarda tokens."""

    __tablename__ = "audit_events"
    id: Mapped[uuid.UUID] = pk()
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[Any | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
