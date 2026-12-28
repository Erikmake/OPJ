"""Línea de comandos de VideoBrain.

  python -m app.cli worker            # trabajador permanente
  python -m app.cli worker --once     # vacía la cola una vez y termina
  python -m app.cli process archivo1.mp4 archivo2.mov   # procesa archivos locales de punta a punta

  # Edición desde el chat de Claude Code (el agente hace de director editorial, sin API):
  python -m app.cli transcribe video.mp4 --out trabajo/video        # transcripción + instrucciones para el agente
  python -m app.cli process video.mp4 --transcript trabajo/video/transcripcion.json \
      --plan trabajo/video/plan.json --export salida/video           # corta, edita y deja los clips y textos
  python -m app.cli doctor            # revisa que la máquina pueda editar (FFmpeg, filtros, modelos)
  python -m app.cli cleanup [--dry-run]
  python -m app.cli learn
  python -m app.cli seed-demo         # crea cuentas simuladas de TikTok e Instagram
  python -m app.cli gen-key           # genera TOKEN_ENCRYPTION_KEY
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import func, select

from app.config import video_config
from app.database.models import Account, Clip, CostEvent, ProcessingRun, Recording, Script
from app.database.session import get_sessionmaker
from app.services import animations, editorial, media, queue, transcription, voice_clone
from app.services.learning import recommendations, run_learning
from app.services.material import load_library, set_library
from app.services.retention import cleanup
from app.services.storage import get_storage
from app.workers.runner import HANDLERS, run_forever, tick


def cmd_transcribe(video: str, out: str, material: str | None = None) -> int:
    src, outdir = Path(video), Path(out)
    if not src.exists():
        print(f"No existe: {video}", file=sys.stderr)
        return 1
    outdir.mkdir(parents=True, exist_ok=True)
    info = media.probe(src)
    t0 = time.monotonic()
    result = transcription.get_transcriber().transcribe(src, info.duration)
    secs = time.monotonic() - t0
    transcription.save_transcript(result, outdir / "transcripcion.json")
    lib = load_library(material) if material else None  # transcribe los audios aparte y los deja en caché
    plan_path = outdir / "plan.json"
    brief = (
        "# Encargo para el agente editorial\n\n"
        "Lee todo este archivo, decide qué publicar y escribe el plan en JSON (solo JSON, sin comentarios) en "
        f"`{plan_path}`. Luego ejecuta el comando `process` indicado en `.claude/skills/editar-video/SKILL.md`.\n\n"
        "## Ejemplo de formato del plan\n```json\n"
        + json.dumps(editorial.plan_template(), ensure_ascii=False, indent=2)
        + "\n```\n\n---\n\n" + editorial.system_prompt()
        + "\n\n---\n\n# Grabación\n" + editorial.format_segments(result.segments, info.duration) + "\n"
        + ((("\n---\n\n" + tips) if (tips := animations.advice(result.segments)) else ""))
        + (("\n---\n\n" + lib.brief()) if lib and lib.brief() else "")
    )
    (outdir / "para_el_agente.md").write_text(brief, encoding="utf-8")
    print(json.dumps({"video": src.name, "duration_min": round(info.duration / 60, 2),
                      "transcription_provider": result.provider, "transcription_seconds": round(secs, 1),
                      "segments": len(result.segments), "words": len(result.full_text.split()),
                      "brief": str(outdir / "para_el_agente.md"), "plan_expected_at": str(plan_path)},
                     ensure_ascii=False, indent=2))
    return 0


def _export(db, rid, outdir: Path) -> list[str]:
    """Copia los clips terminados a una carpeta con sus textos listos para pegar."""
    outdir.mkdir(parents=True, exist_ok=True)
    storage = get_storage()
    clips = db.scalars(select(Clip).where(Clip.recording_id == rid, Clip.storage_key.is_not(None))
                       .order_by(Clip.start_time)).all()
    lines, files = [f"# Clips de {db.get(Recording, rid).original_filename}\n"], []
    for n, c in enumerate(clips, 1):
        target = outdir / f"clip-{n}.mp4"
        storage.download_to(c.storage_key, target)
        files.append(str(target))
        qc = c.qc_report or {}
        lines.append(f"## Clip {n} · {c.duration or 0:.0f} s · {'QC ok' if qc.get('passed') else 'QC con problemas'}")
        spans = qc.get("ranges") or [[c.start_time, c.end_time]]
        where = " + ".join(f"{a:.1f}–{b:.1f}" for a, b in spans)
        extra = f" · velocidad {qc['speed']}×" if qc.get("speed") else ""
        lines.append(f"{'Narrado solo con audios, basado en ' if qc.get('voice_only') else 'Original '}{where} s{extra} · gancho hablado: «{c.hook}»")
        for a in qc.get("audios") or []:
            pos = "abre el video" if a["antes_del_tramo"] is None else f"antes del tramo {a['antes_del_tramo'] + 1}"
            lines.append(f"{'**Voz clonada con IA**' if a.get('voz_ia') else 'Audio aparte'} `{a['file']}` ({a['seconds']} s, {pos}): «{a['text']}»")
        if qc.get("voz_ia"):
            lines.append("**Doblado: toda la voz es la voz clonada con IA de la persona**")
        if voice_clone.in_report(qc):
            lines.append("\n> ⚠ **Antes de publicar, activa la etiqueta de contenido generado con IA** (TikTok e Instagram).\n")
        hc = qc.get("hook_clip")
        if hc:
            lines.append(f"Gancho hablado ({hc['seconds']} s, sacado de {hc['from']} s del original): «{hc['text']}»")
        hook_text = (qc.get("hook_overlay") or {}).get("text")
        if hook_text:
            lines.append(f"Gancho en pantalla (2 s): «{hook_text}»")
        lines.append("")
        for sc in db.scalars(select(Script).where(Script.clip_id == c.id).order_by(Script.platform)):
            lines.append(f"### {sc.platform}\n**{sc.title}**\n\n{sc.description}\n\n{' '.join(sc.hashtags or [])}\n")
    (outdir / "textos.md").write_text("\n".join(lines), encoding="utf-8")
    files.append(str(outdir / "textos.md"))
    return files


def cmd_process(files: list[str], transcript: str | None = None, plan: str | None = None,
                export: str | None = None, material: str | None = None, draft: bool = False) -> int:
    if draft and not export:
        print("--borrador se usa con --export", file=sys.stderr)
        return 1
    if (transcript or plan or export) and len(files) != 1:
        print("--transcript, --plan y --export se usan con un solo video", file=sys.stderr)
        return 1
    keep_engine = False
    # los audios aparte se transcriben antes de fijar la transcripción guardada del video
    library = load_library(material) if material else None
    set_library(library)
    if transcript:
        transcription.set_transcriber(transcription.SavedTranscriber(transcript))
    if plan:
        provider = editorial.PlanFileEditorial(plan, library)
        segs = transcription.get_transcriber().transcribe(Path(files[0]), 0).segments
        try:  # se valida antes de encolar: un plan mal escrito no debe entrar en reintentos
            decided = provider.plan(segs, 0)
        except editorial.PlanFileError as exc:
            print(f"Plan inválido: {exc}", file=sys.stderr)
            return 1
        editorial.set_editorial(provider)
        if draft and any(c.style == "demo" for c in decided.clips):
            keep_engine = True
    if draft:  # mismos cortes, voz y textos, en tamaño chico y sin animaciones (demo sí las necesita)
        cfg = video_config()
        cfg["output"].update(draft_width=540, preset="ultrafast", maxrate="2M", bufsize="4M")
        if not keep_engine:
            cfg["style"]["engine"] = "ass"
    storage = get_storage()
    with get_sessionmaker()() as db:
        ids = []
        for f in files:
            path = Path(f)
            if not path.exists():
                print(f"No existe: {f}", file=sys.stderr)
                return 1
            rec = Recording(original_filename=path.name, status="uploaded")
            db.add(rec)
            db.flush()
            rec.storage_key = f"originals/{rec.id}{path.suffix.lower()}"
            storage.put_file(rec.storage_key, path)
            rec.file_size = path.stat().st_size
            queue.enqueue(db, "process_recording", {"recording_id": str(rec.id)}, dedupe_key=f"process:{rec.id}:1")
            ids.append(rec.id)
        db.commit()
        queue.drain(db, HANDLERS, max_jobs=len(ids) * 3)
        out = []
        for rid in ids:
            rec = db.get(Recording, rid)
            clips = db.scalars(select(Clip).where(Clip.recording_id == rid)).all()
            tokens = dict(db.execute(select(CostEvent.operation, func.sum(CostEvent.quantity))
                                     .where(CostEvent.recording_id == rid, CostEvent.service == "llm")
                                     .group_by(CostEvent.operation)).all())
            usd = db.scalar(select(func.coalesce(func.sum(CostEvent.estimated_cost_usd), 0.0))
                            .where(CostEvent.recording_id == rid)) or 0.0
            stages: dict[str, float] = {}
            for r in db.scalars(select(ProcessingRun).where(ProcessingRun.recording_id == rid)):
                if r.finished_at:
                    secs = (r.finished_at - r.started_at).total_seconds()
                    stages[r.stage] = round(stages.get(r.stage, 0) + secs, 1)
            out.append({"recording": rec.original_filename, "status": rec.status, "error": rec.error_message,
                        "duration_min": round((rec.duration or 0) / 60, 2),
                        "llm_tokens": {k: int(v) for k, v in tokens.items()},
                        "estimated_cost_usd": round(usd, 4), "stage_seconds": stages,
                        "clips": [{"id": str(c.id), "status": c.status, "duration": c.duration, "hook": c.hook,
                                   "file": c.storage_key, "qc_passed": (c.qc_report or {}).get("passed")}
                                  for c in clips]})
        if export:
            out[0]["exported"] = _export(db, ids[0], Path(export))
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_voice(args) -> int:
    """Voz clonada de la propia persona, como un audio más de `materiales/`."""
    from app.services import voice_clone

    if not args.autorizado:
        print("Falta --autorizado: úsalo solo si la persona confirmó que la voz es suya y aprobó este texto", file=sys.stderr)
        return 1
    try:
        segments = transcription.SavedTranscriber(args.transcript).result.segments
        print(json.dumps(voice_clone.generate(args.texto, Path(args.video), segments, *args.muestra, Path(args.out)),
                         ensure_ascii=False, indent=2))
    except (voice_clone.VoiceError, media.MediaError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_dub(args) -> int:
    """El mismo video, con la cara de la persona, y su voz clonada en vez del audio grabado."""
    from app.services import dubbing

    try:
        segments = transcription.SavedTranscriber(args.transcript).result.segments
        audios = load_library(Path(args.material), transcribe=True).audios
        phrases = []
        for item in args.frase:
            name, first, last = item.rsplit(":", 2)
            if name not in audios:
                raise dubbing.DubError(f"No está {name} en {args.material}")
            phrases.append((audios[name], int(first), int(last)))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        result, info = dubbing.dub(Path(args.video), segments, phrases, out / "doblado.mp4")
        transcription.save_transcript(result, out / "transcripcion.json")
        print(json.dumps({**info, "video": str(out / "doblado.mp4"), "segments": [s.text for s in result.segments]}, ensure_ascii=False, indent=2))
    except (dubbing.DubError, media.MediaError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_capture(url: str, out: str, extra: list[str]) -> int:
    """Captura de una página pública para usarla como material del estilo demo (ver scripts/capture.mjs)."""
    import subprocess
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "scripts" / "capture.mjs"
    env = {**os.environ}
    for g in ("/usr/local/lib/node_modules_global", "/opt/node-tools/node_modules"):
        if Path(g).exists():
            env["NODE_PATH"] = f"{env.get('NODE_PATH', '')}:{g}".strip(":")
    try:
        proc = subprocess.run(["node", str(script), url, out, *extra], capture_output=True, text=True, timeout=180, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"No se pudo capturar: {exc}", file=sys.stderr)
        return 1
    if proc.returncode != 0:
        print((proc.stderr or proc.stdout).strip(), file=sys.stderr)
        return proc.returncode
    print(proc.stdout.strip())
    return 0


def cmd_doctor() -> int:
    """Revisa que la máquina pueda editar: FFmpeg y sus filtros, modelo de ruido, fuentes y librerías."""
    import importlib.util

    from app.services import audio_enhance

    cfg = video_config()
    rows: list[tuple[str, bool, bool, str]] = []  # (nombre, ok, crítico, detalle)

    def add(name: str, ok: bool, critical: bool, detail: str = "") -> None:
        rows.append((name, ok, critical, detail))

    add("ffmpeg y ffprobe", shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None, True,
        "instalar con apt-get install ffmpeg")
    for flt in ("ass", "loudnorm", "dynaudnorm", "atempo", "alimiter", "afftdn", "highpass", "equalizer"):
        add(f"filtro {flt}", audio_enhance.ffmpeg_has_filter(flt), True, "FFmpeg sin ese filtro: usa una versión completa")
    model = audio_enhance.rnnoise_model_path(cfg)
    add("filtro arnndn", audio_enhance.ffmpeg_has_filter("arnndn"), False, "sin él se usa solo afftdn")
    add("modelo de ruido RNNoise", model is not None, False, "bash scripts/setup_editor.sh lo descarga; sin él la limpieza es más débil")
    fonts = subprocess.run(["fc-list"], capture_output=True, text=True).stdout if shutil.which("fc-list") else ""
    add("fuente DejaVu Sans (subtítulos y gráficos)", "dejavu sans" in fonts.lower(), False, "apt-get install fonts-dejavu-core")
    for mod, why in (("faster_whisper", "transcripción local"), ("cv2", "encuadre por rostro"), ("numpy", "cálculos")):
        add(f"librería {mod}", importlib.util.find_spec(mod) is not None, mod == "faster_whisper", why)
    from app.services import remotion_layer

    add("Node + Remotion (gráficos animados)", remotion_layer.available(), False,
        "bash scripts/setup_editor.sh lo instala; sin él se usan los gráficos ASS, más simples")
    add("filtro zscale (video HDR de teléfono)", audio_enhance.ffmpeg_has_filter("zscale"), False,
        "FFmpeg sin zscale: los videos HDR no se podrán convertir a color normal")
    from app.services import stabilization

    add("filtros vid.stab (estabilizar cámara en mano)", stabilization.available(), False,
        "FFmpeg sin vid.stab: los videos movidos salen sin estabilizar")
    node_has_playwright = bool(shutil.which("node")) and subprocess.run(
        ["node", "-e", "require('playwright')"], capture_output=True,
        env={**os.environ, "NODE_PATH": f"{os.environ.get('NODE_PATH', '')}:/usr/local/lib/node_modules_global:/opt/node-tools/node_modules"},
    ).returncode == 0
    add("Playwright (capturas de páginas para el estilo demo)", node_has_playwright, False,
        "opcional: `npm i -g playwright`; sin él no se pueden sacar capturas con `capture` (sí usar imágenes subidas)")
    from app.services import voice_clone

    add("voz clonada (opcional)", voice_clone.available(), False, "solo si se va a usar: bash scripts/setup_voz.sh (~6 GB)")
    width = max(len(r[0]) for r in rows)
    failed_critical = False
    for name, ok, critical, detail in rows:
        mark = "✓" if ok else ("✗" if critical else "!")
        failed_critical |= (not ok and critical)
        print(f"{mark} {name.ljust(width)}" + ("" if ok else f"  — {detail}"))
    print("Todo listo para editar." if not failed_critical else "Falta algo crítico: revisa las líneas con ✗.")
    return 1 if failed_critical else 0


def cmd_seed_demo() -> int:
    with get_sessionmaker()() as db:
        for platform, name in (("tiktok", "demo_tiktok"), ("instagram", "demo_instagram")):
            exists = db.scalar(select(Account).where(Account.platform == platform, Account.account_name == name))
            if not exists:
                db.add(Account(platform=platform, account_name=name, platform_account_id=f"sim-{platform}",
                               publish_method="assisted"))
        db.commit()
    print("Cuentas simuladas listas")
    return 0


def _account_by_name(db, name: str):
    from sqlalchemy import select

    from app.database.models import Account

    accs = db.scalars(select(Account).where(Account.account_name == name)).all()
    if len(accs) != 1:
        raise SystemExit(f"Cuenta «{name}»: {'no existe' if not accs else 'hay varias con ese nombre (usa el id)'}")
    return accs[0]


def cmd_business(args) -> int:
    """Reporte de mezcla, consultas/ventas, fichas del guionista e incidentes de cuentas."""
    import uuid as _uuid
    from datetime import datetime as _dt
    from datetime import timezone

    from app.database.models import Clip, Lead
    from app.services import business, compliance

    with get_sessionmaker()() as db:
        try:
            if args.cmd == "reporte":
                r = business.mix_report(db, days=args.dias)
                print(json.dumps(r, indent=2, ensure_ascii=False) if args.json else business.format_mix_report(r))
                return 0
            if args.cmd == "consulta":
                if args.id:
                    lead = db.get(Lead, _uuid.UUID(args.id))
                    if lead is None:
                        raise business.BusinessError("Consulta inexistente")
                    business.update_lead(db, lead, status=args.estado, amount_clp=args.monto, product=args.producto)
                else:
                    if not args.codigo and not args.clip:
                        raise business.BusinessError("Indica --codigo (del video) o --clip")
                    lead = business.record_lead(db, code=args.codigo, clip_id=_uuid.UUID(args.clip) if args.clip else None,
                                                status=args.estado or "consulta", product=args.producto,
                                                amount_clp=args.monto, channel=args.canal, note=args.nota or "")
                db.commit()
                print(f"Consulta {lead.id} · {lead.status} · producto {lead.product or '–'}"
                      f"{f' · ${lead.amount_clp:,} CLP'.replace(',', '.') if lead.amount_clp else ''}")
                return 0
            if args.cmd == "fichas":
                if args.accion == "cargar":
                    new, upd = business.load_cards_file(db, args.valor)
                    db.commit()
                    print(f"Fichas nuevas: {new} · actualizadas: {upd}")
                elif args.accion == "vincular":
                    if not args.codigo:
                        raise business.BusinessError("Uso: fichas vincular <clip_id> <código>")
                    clip = db.get(Clip, _uuid.UUID(args.valor))
                    if clip is None:
                        raise business.BusinessError("Clip inexistente")
                    card = business.link_card(db, clip, args.codigo)
                    db.commit()
                    print(f"Clip {str(clip.id)[:8]} unido a la ficha {card.code}")
                else:  # rendimiento
                    rows = business.card_performance(db)
                    if args.json:
                        print(json.dumps({"fichas": rows, "historias": business.story_performance(db)},
                                         indent=2, ensure_ascii=False, default=str))
                        return 0
                    if not rows:
                        print("Aún no hay fichas cargadas.")
                    for r in rows:
                        mv = f"{r['median_views']:.0f}" if r["median_views"] is not None else "–"
                        print(f"{r['code']} [{r['topic']}] {r['status']} · pub {r['publications']} · vistas {mv} · "
                              f"consultas {r['consultas']} · clientes {r['clientes']} · {r['hook'][:60]}")
                    stories = business.story_performance(db)
                    if stories:
                        print("\nPor historia:")
                        for st in stories:
                            mv = f"{st['median_views']:.0f}" if st["median_views"] is not None else "–"
                            print(f"  {st['story_ref']}: {st['publications']} pub · vistas {mv} · "
                                  f"consultas {st['consultas']} · clientes {st['clientes']}")
                return 0
            if args.cmd == "incidente":
                acc = _account_by_name(db, args.cuenta)
                if args.resolver:
                    from sqlalchemy import select

                    from app.database.models import AccountIncident

                    n = 0
                    for inc in db.scalars(select(AccountIncident).where(AccountIncident.account_id == acc.id,
                                                                        AccountIncident.resolved_at.is_(None))):
                        inc.resolved_at = _dt.now(timezone.utc)
                        n += 1
                    db.commit()
                    print(f"Incidentes resueltos en {acc.account_name}: {n}")
                    return 0
                if not args.tipo:
                    raise business.BusinessError(f"Indica --tipo: {', '.join(compliance.INCIDENT_KINDS)}")
                compliance.add_incident(db, acc, args.tipo, args.detalle or "",
                                        clip_id=_uuid.UUID(args.clip) if args.clip else None)
                db.commit()
                print(f"Incidente anotado en {acc.account_name}: {args.tipo}")
                return 0
        except (business.BusinessError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="videobrain")
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("worker")
    w.add_argument("--once", action="store_true")
    p = sub.add_parser("process")
    p.add_argument("files", nargs="+")
    p.add_argument("--transcript", help="transcripcion.json de `transcribe` (no vuelve a transcribir)")
    p.add_argument("--plan", help="plan.json escrito por el agente (proveedor editorial `agente`)")
    p.add_argument("--export", help="carpeta donde dejar clip-N.mp4 y textos.md")
    p.add_argument("--material", help="carpeta con audios grabados aparte e imágenes que el plan puede usar")
    p.add_argument("--borrador", action="store_true", help="vista previa rápida: 540 px y gráficos simples (no publicar)")
    t = sub.add_parser("transcribe")
    t.add_argument("video")
    t.add_argument("--out", required=True)
    t.add_argument("--material", help="carpeta con audios grabados aparte e imágenes (se transcriben y se listan para el agente)")
    c = sub.add_parser("cleanup")
    c.add_argument("--dry-run", action="store_true")
    sub.add_parser("learn")
    sub.add_parser("seed-demo")
    sub.add_parser("gen-key")
    sub.add_parser("doctor")
    cp = sub.add_parser("capture", help="captura de una página pública (material para el estilo demo)")
    cp.add_argument("url")
    cp.add_argument("--out", required=True, help="archivo .png de salida (p. ej. trabajo/<nombre>/materiales/pagina.png)")
    cp.add_argument("--width", type=int, default=1280)
    cp.add_argument("--height", type=int, default=900)
    cp.add_argument("--scale", type=int, default=2, help="densidad de píxeles (2 = nítida)")
    cp.add_argument("--full", action="store_true", help="toda la página, no solo lo visible")
    cp.add_argument("--selector", help="captura solo este elemento (selector CSS)")
    cp.add_argument("--wait", type=int, default=1500, help="milisegundos de espera antes de capturar")
    cp.add_argument("--scroll", type=int, default=0, help="píxeles que baja la página antes de capturar")
    cp.add_argument("--dark", action="store_true", help="pide la versión oscura de la página")
    vz = sub.add_parser("voz", help="dice una frase corta con la voz clonada de la persona (queda como audio aparte)")
    vz.add_argument("texto", help="texto exacto aprobado por la persona; los números, con palabras")
    vz.add_argument("--video", required=True, help="grabación de donde sale la muestra de voz")
    vz.add_argument("--transcript", required=True, help="transcripcion.json de esa grabación")
    vz.add_argument("--muestra", type=int, nargs=2, required=True, metavar=("PRIMERO", "ÚLTIMO"),
                    help="segmentos bien transcritos y sin ruido que sumen 5–20 s")
    vz.add_argument("--out", required=True, help="p. ej. trabajo/<nombre>/materiales/voz-1.wav")
    vz.add_argument("--autorizado", action="store_true", help="la persona confirmó que es su voz y aprobó el texto")
    db_ = sub.add_parser("doblar", help="el mismo video con la cara de la persona y su voz clonada en vez de la grabada")
    db_.add_argument("video")
    db_.add_argument("--transcript", required=True)
    db_.add_argument("--material", required=True, help="carpeta con los audios hechos con `voz`")
    db_.add_argument("--frase", action="append", required=True, metavar="AUDIO:PRIMERO:ÚLTIMO",
                     help="audio y segmentos donde la persona dice esa misma frase; se repite, en orden")
    db_.add_argument("--out", required=True, help="carpeta de salida (doblado.mp4 y transcripcion.json)")
    rp = sub.add_parser("reporte", help="mezcla de temas publicada vs meta, consultas y ventas por tema")
    rp.add_argument("--dias", type=int, default=7)
    rp.add_argument("--json", action="store_true")
    ld = sub.add_parser("consulta", help="anota una consulta o venta que llegó por un video")
    ld.add_argument("--codigo", help="código de seguimiento del video (p. ej. L7K2Q)")
    ld.add_argument("--clip", help="id del clip, si no hay código")
    ld.add_argument("--id", help="id de una consulta ya anotada, para cambiar su estado o monto")
    ld.add_argument("--estado", choices=["consulta", "cliente", "perdido"])
    ld.add_argument("--producto", help="licitacion_pro | cerebro_colectivo | oportunidad_judicial | otro")
    ld.add_argument("--monto", type=int, help="monto de la venta en CLP")
    ld.add_argument("--canal", default="whatsapp")
    ld.add_argument("--nota")
    fc = sub.add_parser("fichas", help="fichas del guionista: cargar, vincular a un clip, rendimiento")
    fc.add_argument("accion", choices=["cargar", "vincular", "rendimiento"])
    fc.add_argument("valor", nargs="?", help="cargar: archivo .json · vincular: id del clip")
    fc.add_argument("codigo", nargs="?", help="vincular: código de la ficha")
    fc.add_argument("--json", action="store_true")
    ic = sub.add_parser("incidente", help="anota un aviso de la plataforma sobre una cuenta")
    ic.add_argument("cuenta", help="nombre de la cuenta")
    ic.add_argument("--tipo", choices=["advertencia", "video_bajado", "restriccion", "suspension", "alcance_bajo"])
    ic.add_argument("--detalle")
    ic.add_argument("--clip")
    ic.add_argument("--resolver", action="store_true", help="marca como resueltos sus incidentes abiertos")
    args = ap.parse_args(argv)

    if args.cmd in ("reporte", "consulta", "fichas", "incidente"):
        return cmd_business(args)

    if args.cmd == "worker":
        if args.once:
            with get_sessionmaker()() as db:
                print(f"Trabajos ejecutados: {tick(db)}")
            return 0
        run_forever()
    elif args.cmd == "process":
        return cmd_process(args.files, args.transcript, args.plan, args.export, args.material, args.borrador)
    elif args.cmd == "transcribe":
        return cmd_transcribe(args.video, args.out, args.material)
    elif args.cmd == "cleanup":
        with get_sessionmaker()() as db:
            print(json.dumps(cleanup(db, dry_run=args.dry_run), indent=2))
            db.commit()
    elif args.cmd == "learn":
        with get_sessionmaker()() as db:
            run_learning(db)
            db.commit()
            print("\n".join(recommendations(db)) or "Aún no hay patrones con evidencia suficiente.")
    elif args.cmd == "seed-demo":
        return cmd_seed_demo()
    elif args.cmd == "doctor":
        return cmd_doctor()
    elif args.cmd == "voz":
        return cmd_voice(args)
    elif args.cmd == "doblar":
        return cmd_dub(args)
    elif args.cmd == "capture":
        extra = ["--width", str(args.width), "--height", str(args.height), "--scale", str(args.scale),
                 "--wait", str(args.wait), "--scroll", str(args.scroll)]
        extra += ["--full"] if args.full else []
        extra += ["--dark"] if args.dark else []
        extra += ["--selector", args.selector] if args.selector else []
        return cmd_capture(args.url, args.out, extra)
    elif args.cmd == "gen-key":
        from cryptography.fernet import Fernet

        print(Fernet.generate_key().decode())
    return 0


if __name__ == "__main__":
    sys.exit(main())
