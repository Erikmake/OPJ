"""Procesamiento completo de una grabación: sondeo → transcripción → directores → cortes → render → QC."""
from __future__ import annotations

import logging
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import retention_config
from app.database.models import (
    Clip,
    CreativeBrief,
    ProcessingRun,
    PromptVersion,
    Recording,
    Script,
    ScriptCard,
    Transcript,
)
from app.services import cost_tracker, media, voice_clone
from app.services.clip_selector import validate_proposals
from app.services.editorial import content_hash, get_editorial, prompt_bundle, trimmed_words
from app.services.glossary import apply_corrections
from app.services.material import AudioInsert, get_library
from app.services.storage import get_storage
from app.services.transcription import Segment, get_transcriber, release_transcriber
from app.services.video_editor import render_clip
from app.services.visual_quality import inspect_video
from app.services.voice_activity import align_to_audio


def _word_time(segments, seg: int, word: int) -> float:
    """Segundos del original en que empieza la palabra `word` del segmento `seg` (0 = el inicio del segmento)."""
    s = segments[seg]
    if 0 < word < len(s.words):
        return s.words[word].start
    return s.start


log = logging.getLogger(__name__)


class _Stage:
    def __init__(self, db: Session, stage: str, recording_id: uuid.UUID, clip_id: uuid.UUID | None = None):
        self.db, self.run = db, ProcessingRun(stage=stage, recording_id=recording_id, clip_id=clip_id)

    def __enter__(self):
        self.db.add(self.run)
        self.db.flush()
        self.t0 = time.time()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.run.finished_at = datetime.now(timezone.utc)
        if self.run.status == "running":
            self.run.status = "failed" if exc else "done"
        if exc:
            self.run.error_message = str(exc)[:2000]
        self.db.flush()
        return False

    @property
    def elapsed(self) -> float:
        return time.time() - self.t0


def screen_texts(items: list[dict]) -> list[str]:
    """Todo lo que se lee en gráficos y tarjetas, para el revisor de cumplimiento."""
    out: list[str] = []

    def walk(v) -> None:
        if isinstance(v, dict):
            parts = [str(v[k]).strip() for k in ("kicker", "title", "prefix", "value", "suffix", "label", "text", "display", "meta")
                     if isinstance(v.get(k), (str, int, float)) and str(v[k]).strip()]
            if parts:
                out.append(" ".join(parts))
            for k in ("items", "bars", "left", "right", "points", "places", "scenes"):
                walk(v.get(k))
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str) and v.strip():
            out.append(v.strip())

    walk(items)
    return out


def ensure_prompt_versions(db: Session) -> dict[str, PromptVersion]:
    """Versiona automáticamente las instrucciones de los directores cuando cambian en el repositorio."""
    active: dict[str, PromptVersion] = {}
    for director, text in prompt_bundle().items():
        h = content_hash(text)
        latest = db.scalar(
            select(PromptVersion).where(PromptVersion.director == director).order_by(PromptVersion.version.desc())
        )
        current = db.scalar(select(PromptVersion).where(
            PromptVersion.director == director, PromptVersion.status == "active"))
        if current and current.content_hash == h:
            active[director] = current
            continue
        if current:
            current.status = "retired"
        pv = PromptVersion(director=director, version=(latest.version + 1) if latest else 1, prompt_content=text,
                           content_hash=h, status="active",
                           change_reason="Versión inicial" if not latest else "Cambio detectado en instructions/")
        db.add(pv)
        db.flush()
        active[director] = pv
    return active


def _auto_approve(db: Session, rec: Recording) -> None:
    """Solo para cuentas con publicación automática habilitada explícitamente (desactivada por defecto)."""
    from app.database.models import Account
    from app.services.publishing import approve_clip

    auto = db.scalars(select(Account).where(Account.enabled.is_(True), Account.auto_publish_enabled.is_(True))).all()
    if not auto:
        return
    for clip in db.scalars(select(Clip).where(Clip.recording_id == rec.id, Clip.status == "pending_review")):
        if voice_clone.in_report(clip.qc_report):
            continue  # la etiqueta de IA la activa una persona al publicar
        approve_clip(db, clip, [a.id for a in auto])


def process_recording(db: Session, payload: dict) -> None:
    rec = db.get(Recording, uuid.UUID(payload["recording_id"]))
    if rec is None:
        raise ValueError("Grabación inexistente")
    if rec.status in ("processed", "no_content"):
        return  # idempotente: no reprocesar
    storage = get_storage()
    rec.status = "processing"
    rec.error_message = None
    db.commit()

    workdir = Path(tempfile.mkdtemp(prefix="vb-"))
    try:
        _process(db, rec, storage, workdir)
    except Exception as exc:
        # Sin esto la grabación quedaba «en proceso» para siempre. Si la cola reintenta, vuelve a «processing».
        db.rollback()
        rec.status, rec.error_message = "failed", str(exc)[:2000]
        db.commit()
        raise
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _process(db: Session, rec: Recording, storage, workdir: Path) -> None:
    src = storage.download_to(rec.storage_key, workdir / ("original" + Path(rec.original_filename).suffix.lower()))

    # 1. Sondeo técnico: un archivo dañado se marca como fallido sin reintentos
    with _Stage(db, "probe", rec.id) as st:
        try:
            probe = media.probe(src)
        except media.MediaError as exc:
            st.run.status, st.run.error_message = "failed", str(exc)[:2000]
            rec.status, rec.error_message = "failed", str(exc)[:2000]
            db.commit()
            return
        rec.duration = probe.duration
        rec.file_size = src.stat().st_size
        rec.width, rec.height = probe.display_size
        days = int(retention_config().get("originals_days", 30))
        rec.retention_until = rec.upload_date + timedelta(days=days)
    db.commit()

    # 2. Transcripción (se reutiliza si ya existía de un intento anterior)
    transcript = db.scalar(select(Transcript).where(Transcript.recording_id == rec.id))
    if transcript is None:
        with _Stage(db, "transcription", rec.id) as st:
            tr = get_transcriber().transcribe(src, probe.duration)
            transcript = Transcript(recording_id=rec.id, full_text=tr.full_text, language=tr.language,
                                    segments_json=[s.to_dict() for s in tr.segments], provider=tr.provider)
            db.add(transcript)
            cost_tracker.compute_seconds(db, "transcription", st.elapsed, recording_id=rec.id)
            release_transcriber()  # el render necesita esa memoria (trabajador de 2 GB)
        db.commit()
    segments = [Segment.from_dict(s) for s in transcript.segments_json]
    if probe.audio_codec:
        segments = align_to_audio(segments, src)

    # Limpieza de clips de intentos fallidos anteriores
    for old in db.scalars(select(Clip).where(Clip.recording_id == rec.id,
                                             Clip.status.in_(["proposed", "rendering", "render_failed"]))):
        db.delete(old)
    db.flush()

    # 3. Directores creativos
    versions = ensure_prompt_versions(db)
    with _Stage(db, "editorial", rec.id) as st:
        plan = get_editorial().plan(segments, probe.duration)
        cost_tracker.llm_tokens(db, plan.usage, recording_id=rec.id)
        brief = CreativeBrief(
            recording_id=rec.id, director=plan.director, subject=plan.subject, central_idea=plan.central_idea,
            target_audience=plan.target_audience, hook=plan.hook, editorial_decision=plan.editorial_decision,
            reasoning=plan.reasoning, provider=plan.provider,
            prompt_version_id=versions.get(plan.director).id if versions.get(plan.director) else None,
        )
        db.add(brief)
        db.flush()
    library = get_library()
    cuts = validate_proposals(plan.clips, segments, probe.duration, library) if plan.editorial_decision == "publish" else []
    if not cuts:
        rec.status = "no_content"
        rec.error_message = "Sin fragmentos publicables: " + (plan.reasoning or "")[:500]
        db.commit()
        return

    # Lo que se lee: transcripción corregida por el plan (los tiempos y la numeración siguen siendo los originales)
    shown = apply_corrections(segments, plan.corrections)
    for cut in cuts:
        if cut.proposal.voice_only:
            continue  # lo que se oye son los audios
        said = [w.word for i in cut.segment_indices() for w in shown[i].words
                if any(a <= (w.start + w.end) / 2 <= b for a, b in cut.spans)]
        cut.text = " ".join(said) or cut.text

    # 4. Render + control de calidad por clip
    rendered_days = int(retention_config().get("rendered_days", 14))
    made: list[Clip] = []
    for cut in cuts:
        p = cut.proposal
        clip = Clip(recording_id=rec.id, transcript_id=transcript.id, brief_id=brief.id, start_time=cut.start,
                    end_time=cut.end, selected_text=cut.text, hook=p.hook, topic=p.topic, hook_type=p.hook_type,
                    narrative_structure=p.narrative_structure, director=plan.director,
                    editing_style=p.style, status="rendering")
        db.add(clip)
        made.append(clip)
        db.flush()
        if p.card:
            card = db.scalar(select(ScriptCard).where(ScriptCard.code == p.card.strip()))
            if card is not None:
                clip.script_card_id, card.status = card.id, "recorded"
            else:
                log.warning("El plan cita la ficha %s, que no está cargada (usa `fichas cargar`)", p.card)
        for platform, copy in p.copy.items():
            db.add(Script(clip_id=clip.id, platform=platform, title=copy.title[:300], description=copy.description,
                          hashtags=copy.hashtags, spoken_script=cut.text, version=1))
        db.commit()
        try:
            with _Stage(db, "render", rec.id, clip.id) as st:
                result = render_clip(
                    src, probe, cut.start, cut.end, [shown[i] for i in cut.segment_indices()],
                    workdir, f"clip-{clip.id}", spans=cut.spans, hook=p.hook_overlay,
                    inserts=[AudioInsert(library.audios[i["file"]], i["before_range"], i["card"],
                                         library.images.get((i["card"] or {}).get("image", "")))
                             for i in cut.inserts],
                    opener=cut.opener, opener_segments=[shown[cut.opener_segment]] if cut.opener_segment is not None else None,
                    overlays=[{**o, "at": _word_time(segments, o["at_segment"], o.get("at_word", 0)),
                               **({"path": str(library.images[o["file"]])}
                                  if o.get("type") in ("image", "cta") and library and o.get("file") in library.images else {})}
                              for o in p.overlays
                              if 0 <= o.get("at_segment", -1) < len(segments)],
                    voice_only=p.voice_only, style=p.style, captions_mode=p.captions or None, emphasis=p.emphasis, names=p.names,
                    zooms=[{**z, "at": _word_time(segments, z["at_segment"], z.get("at_word", 0))}
                           for z in p.zooms if 0 <= z.get("at_segment", -1) < len(segments)])
                cost_tracker.compute_seconds(db, "render", result.cpu_seconds, recording_id=rec.id, clip_id=clip.id)
            with _Stage(db, "quality_control", rec.id, clip.id):
                report = inspect_video(result.output)
                report["removed_silence_seconds"] = round(result.removed_seconds, 2)
                report["face_found"] = result.crop.face_found
                report["face_zoom"] = result.crop.zoom
                report["stabilization"] = result.stabilization
                report["ranges"] = [[round(a, 1), round(b, 1)] for a, b in cut.spans]
                report["speed"] = result.speed
                report["speech_wpm"] = result.wpm
                report["audio"] = result.loudness
                report["hook_overlay"] = p.hook_overlay
                if cut.inserts:
                    report["audios"] = [{"file": i["file"], "antes_del_tramo": i["before_range"],
                                         "seconds": round(library.audios[i["file"]].duration, 1),
                                         "text": library.audios[i["file"]].text,
                                         "voz_ia": library.audios[i["file"]].synthetic} for i in cut.inserts]
                if cut.opener:
                    report["hook_clip"] = {"segment": cut.opener_segment, "seconds": round(cut.opener[1] - cut.opener[0], 1),
                                           "from": round(cut.opener[0], 1),
                                           "text": " ".join(w.word for w in trimmed_words(
                                               segments[cut.opener_segment], int(p.hook_clip.get("drop_start_words", 0)),
                                               int(p.hook_clip.get("drop_end_words", 0))))}
                report["overlays"] = [o.get("type") for o in p.overlays]
                report["screen_texts"] = screen_texts([*p.overlays, *((i["card"] or {}) for i in cut.inserts)])
                report["style"] = p.style
                report["voice_only"] = p.voice_only
                report["voz_ia"] = voice_clone.synthetic_text(src) is not None  # grabación doblada
                report["zooms"] = len(p.zooms)
            clip.duration = result.duration
            clip.qc_report = report
            clip.storage_key = f"clips/{clip.id}.mp4"
            clip.thumbnail_key = f"clips/{clip.id}.jpg"
            storage.put_file(clip.storage_key, result.output, "video/mp4")
            storage.put_file(clip.thumbnail_key, result.thumbnail, "image/jpeg")
            cost_tracker.storage_gb_days(db, "rendered_clip", result.output.stat().st_size, rendered_days,
                                         recording_id=rec.id, clip_id=clip.id)
            clip.status = "pending_review" if report["passed"] else "qc_failed"
        except Exception as exc:  # noqa: BLE001 - un clip fallido no detiene a los demás
            log.exception("Render falló")
            clip.status = "render_failed"
            clip.qc_report = {"passed": False, "error": str(exc)[:2000]}
        db.commit()

    if rec.file_size:
        cost_tracker.storage_gb_days(db, "original", rec.file_size,
                                     int(retention_config().get("originals_days", 30)), recording_id=rec.id)
    rec.status = "processed"
    errors = [c.qc_report["error"] for c in made if c.status == "render_failed"]
    if len(errors) == len(made):  # ningún video salió: que se vea el motivo y se pueda reprocesar
        rec.status, rec.error_message = "failed", "Falló la edición: " + errors[0]
    _auto_approve(db, rec)
    db.commit()
