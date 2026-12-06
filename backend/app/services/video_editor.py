"""Render del video final con FFmpeg: une tramos, recorta silencios, acelera al ritmo objetivo, vertical 1080×1920,
subtítulos, gancho y gráficos, voz limpia y volumen fijo."""
from __future__ import annotations

import copy
import random
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.config import REPO_ROOT, video_config
from app.services import audio_enhance, media
from app.services.captions import build_ass, build_timeline, map_time, remap_words
from app.services.framing import Crop, compute_crop
from app.services.overlays import TimedOverlay, build_overlay_layer, default_seconds
from app.services.transcription import Segment, Word


@dataclass
class RenderResult:
    output: Path
    thumbnail: Path
    duration: float
    removed_seconds: float
    crop: Crop
    cpu_seconds: float
    speed: float = 1.0
    wpm: float = 0.0
    loudness: dict = field(default_factory=dict)  # medición de la 1.ª pasada de volumen y objetivo
    overlays_drawn: int = 0


def keep_intervals(src: Path, start: float, end: float, cfg: dict) -> list[tuple[float, float]]:
    if not cfg.get("enabled", True):
        return [(start, end)]
    silences = media.detect_silences(src, start, end, cfg["noise_db"], cfg["min_silence"])
    gap = float(cfg.get("keep_gap", 0.18)) / 2
    keep, cursor = [], start
    for s, e in silences:
        a, b = cursor, s + gap
        if b - a > 0.05:
            keep.append((a, min(b, end)))
        cursor = max(cursor, e - gap)
    if end - cursor > 0.05:
        keep.append((cursor, end))
    return keep or [(start, end)]


def _music_track(cfg: dict) -> Path | None:
    if not cfg.get("enabled"):
        return None
    folder = REPO_ROOT / cfg.get("directory", "music")
    tracks = sorted(p for p in folder.glob("*") if p.suffix.lower() in {".mp3", ".m4a", ".wav", ".aac"}) if folder.exists() else []
    return random.choice(tracks) if tracks else None


def render_clip(src: Path, probe: media.ProbeResult, start: float, end: float,
                segments: list[Segment], workdir: Path, name: str, *,
                spans: list[tuple[float, float]] | None = None, hook: dict | None = None,
                overlays: list[dict] | None = None, opener: tuple[float, float] | None = None,
                opener_segments: list[Segment] | None = None) -> RenderResult:
    """Renderiza un video. `spans` son los tramos del original (segundos) que se unen en orden; sin ellos se usa
    [start, end]. `segments` deben ser solo los de esos tramos. `overlays` traen `at` (segundos del original).
    `opener` es el gancho hablado: una frase corta del original (de cualquier parte) que va antes del cuerpo."""
    cfg = video_config()
    out_cfg = cfg["output"]
    W, H, fps = int(out_cfg["width"]), int(out_cfg["height"]), int(out_cfg["fps"])
    workdir.mkdir(parents=True, exist_ok=True)
    t0 = time.process_time()
    wall0 = time.time()
    spans = spans or [(start, end)]
    has_audio = bool(probe.audio_codec)

    # 1. Tramos conservados (sin silencios largos), unidos en orden
    keep: list[tuple[float, float]] = []
    for a, b in spans:
        keep += keep_intervals(src, a, b, cfg.get("silence", {})) if has_audio else [(a, b)]
    open_len = (opener[1] - opener[0]) if opener else 0.0
    timeline = build_timeline(keep, offset=open_len)
    total = sum(b - a for a, b in keep) + open_len
    # el recorte por palabra deja fuera palabras de los segmentos (p. ej. «Ya que»): no deben salir en los subtítulos
    def _inside(w, spans_):
        mid = (w.start + w.end) / 2
        return any(a <= mid <= b for a, b in spans_)

    body_segments = [Segment(s.start, s.end, s.text, [w for w in s.words if _inside(w, spans)]) for s in segments]
    open_words = []
    if opener:
        oa, ob = opener
        open_words = [w for s in (opener_segments or []) for w in s.words if oa <= (w.start + w.end) / 2 <= ob]

    # 2. Ritmo de habla -> velocidad (igual para todos los videos, hable lento o rápido)
    words_all = [w for seg in body_segments for w in seg.words] + open_words
    wpm = audio_enhance.speech_rate_wpm(words_all, total) if has_audio else 0.0
    speed = audio_enhance.choose_speed(wpm, cfg, total, float(cfg["clips"]["max_duration"])) if has_audio else 1.0
    final_total = total / speed

    # 3. Encuadre vertical
    src_w, src_h = probe.display_size
    crop = compute_crop(src, start, end, src_w, src_h, W, H, bool(cfg["framing"].get("face_tracking")),
                        int(cfg["framing"].get("sample_frames", 12)))

    # 4. Subtítulos + gancho + gráficos (tiempos del video final, ya acelerado)
    ass_path = workdir / f"{name}.ass"
    drawn = 0
    if cfg["captions"].get("enabled", True):
        words = [Word((w.start - opener[0]) / speed, (w.end - opener[0]) / speed, w.word) for w in open_words]
        words += remap_words(body_segments, timeline, speed)
        extra_style, extra_events = "", []
        timed = []
        for o in overlays or []:
            at = map_time(float(o["at"]), timeline)
            if at is not None:
                ts = at / speed
                timed.append(TimedOverlay(o, ts, ts + default_seconds(o)))
        if hook or timed:
            extra_style, extra_events = build_overlay_layer(
                hook, timed, cfg, W, final_total,
                # con gancho hablado, la tarjeta dura lo que dura esa frase (entre 1,5 y 3 s)
                min(3.0, max(1.5, open_len / speed)) if opener else float(cfg.get("overlays", {}).get("hook_seconds", 2.0)))
            drawn = len(extra_events)
        ass_path.write_text(build_ass(words, cfg["captions"], W, H, extra_style, extra_events), encoding="utf-8")

    # 5. Grafo de filtros. Entrada con búsqueda rápida al inicio; los tramos se expresan relativos a `start`.
    pieces = ([opener] if opener else []) + keep  # el gancho hablado va primero
    start = min([start] + [a for a, _ in pieces])
    end = max([end] + [b for _, b in pieces])
    inputs = ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(src)]
    parts, labels, a_parts, a_labels = [], [], [], []
    for i, (a, b) in enumerate(pieces):
        ra, rb = a - start, b - start
        parts.append(f"[0:v]trim=start={ra:.3f}:end={rb:.3f},setpts=PTS-STARTPTS[v{i}]")
        if has_audio:
            seg_a = f"[0:a]atrim=start={ra:.3f}:end={rb:.3f},asetpts=PTS-STARTPTS[a{i}]"
            parts.append(seg_a)
            a_parts.append(seg_a)
            labels.append(f"[v{i}][a{i}]")
            a_labels.append(f"[a{i}]")
        else:
            labels.append(f"[v{i}]")
    if has_audio:
        parts.append(f"{''.join(labels)}concat=n={len(pieces)}:v=1:a=1[vc0][ac]")
        a_parts.append(f"{''.join(a_labels)}concat=n={len(pieces)}:v=0:a=1[ac]")
    else:
        parts.append(f"{''.join(labels)}concat=n={len(pieces)}:v=1:a=0[vc0]")
        inputs += ["-f", "lavfi", "-t", f"{final_total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        parts.append("[1:a]anull[ac]")

    speed_v = f",setpts=PTS/{speed}" if speed != 1.0 else ""
    vf = (f"[vc0]null{speed_v}[vc];[vc]crop={crop.w}:{crop.h}:{crop.x}:{crop.y},scale={W}:{H}:flags=lanczos,"
          f"setsar=1,fps={fps},format=yuv420p")
    if cfg["captions"].get("enabled", True):
        vf += f",ass={ass_path.as_posix()}"
    parts.append(vf + "[vout]")

    # 6. Voz: limpieza + ritmo + nivelación; volumen exacto con loudnorm en dos pasadas
    loudness: dict = {}
    if has_audio:
        acfg, measured = cfg, None
        if cfg.get("audio", {}).get("enabled", True):
            def measure(c: dict) -> dict | None:
                graph = ";".join(a_parts + [f"[ac]{audio_enhance.voice_chain(c, speed, None, final_limit=False)}[m]"])
                proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *inputs, "-filter_complex", graph,
                                       "-map", "[m]", "-f", "null", "-"], capture_output=True, text=True, timeout=1800)
                return audio_enhance.parse_loudnorm_json(proc.stderr)

            denoise = "rnnoise" if audio_enhance.rnnoise_model_path(cfg) else "fft"
            measured = measure(cfg)
            if measured is None or float(measured["input_i"]) < -55:
                # la limpieza dejó el audio vacío (solo ruido/música/silencio): se repite sin reducción de ruido
                plain = copy.deepcopy(cfg)
                plain["audio"]["denoise"] = {}
                again = measure(plain)
                if again is not None:
                    acfg, measured, denoise = plain, again, "ninguna (la limpieza borraba la señal)"
            loudness = {"measured_input_lufs": float(measured["input_i"]) if measured else None,
                        "target_lufs": out_cfg.get("loudness_target_lufs", -14), "denoise": denoise}
        parts.append(f"[ac]{audio_enhance.voice_chain(acfg, speed, measured)}[voice]")
    else:
        parts.append("[ac]anull[voice]")
    music = _music_track(cfg.get("music", {}))
    if music:
        idx = 2 if not has_audio else 1
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        vol = float(cfg["music"].get("volume", 0.08))
        parts.append(f"[{idx}:a]volume={vol},aresample={out_cfg['audio_rate']}[bg]")
        parts.append("[voice][bg]amix=inputs=2:duration=first:normalize=0[aout]")
    else:
        parts.append("[voice]anull[aout]")

    output = workdir / f"{name}.mp4"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs,
        "-filter_complex", ";".join(parts), "-map", "[vout]", "-map", "[aout]",
        "-c:v", out_cfg.get("video_codec", "libx264"), "-preset", out_cfg.get("preset", "medium"),
        "-crf", str(out_cfg.get("crf", 20)), "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(fps),
        "-c:a", out_cfg.get("audio_codec", "aac"), "-b:a", out_cfg.get("audio_bitrate", "160k"), "-ac", "2",
        "-t", f"{final_total:.3f}", "-movflags", "+faststart", "-map_metadata", "-1", str(output),
    ]
    media.run(cmd, timeout=3600)

    thumb = workdir / f"{name}.jpg"
    media.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.0, final_total / 2):.2f}", "-i", str(output),
               "-frames:v", "1", "-q:v", "3", str(thumb)], timeout=120)
    # ffmpeg corre como proceso hijo: el costo de CPU se aproxima por tiempo de reloj
    cpu = max(time.process_time() - t0, time.time() - wall0)
    covered = sum(b - a for a, b in spans) + open_len
    return RenderResult(output, thumb, final_total, covered - total, crop, cpu, speed=speed, wpm=round(wpm, 1),
                        loudness=loudness, overlays_drawn=drawn)
