"""Render del clip final con FFmpeg: cortes sin silencios, vertical 1080×1920, subtítulos, audio normalizado."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import REPO_ROOT, video_config
from app.services import media
from app.services.captions import build_ass, build_timeline, remap_words
from app.services.framing import Crop, compute_crop
from app.services.transcription import Segment


@dataclass
class RenderResult:
    output: Path
    thumbnail: Path
    duration: float
    removed_seconds: float
    crop: Crop
    cpu_seconds: float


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
                segments: list[Segment], workdir: Path, name: str) -> RenderResult:
    cfg = video_config()
    out_cfg = cfg["output"]
    W, H, fps = int(out_cfg["width"]), int(out_cfg["height"]), int(out_cfg["fps"])
    workdir.mkdir(parents=True, exist_ok=True)
    t0 = time.process_time()
    wall0 = time.time()

    keep = keep_intervals(src, start, end, cfg.get("silence", {})) if probe.audio_codec else [(start, end)]
    timeline = build_timeline(keep)
    total = sum(b - a for a, b in keep)

    src_w, src_h = probe.display_size
    crop = compute_crop(src, start, end, src_w, src_h, W, H, bool(cfg["framing"].get("face_tracking")),
                        int(cfg["framing"].get("sample_frames", 12)))

    ass_path = workdir / f"{name}.ass"
    if cfg["captions"].get("enabled", True):
        words = remap_words(segments, timeline)
        ass_path.write_text(build_ass(words, cfg["captions"], W, H), encoding="utf-8")

    # Entrada con búsqueda rápida al inicio del clip; los tramos se expresan relativos a `start`.
    inputs = ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(src)]
    parts, labels = [], []
    for i, (a, b) in enumerate(keep):
        ra, rb = a - start, b - start
        parts.append(f"[0:v]trim=start={ra:.3f}:end={rb:.3f},setpts=PTS-STARTPTS[v{i}]")
        if probe.audio_codec:
            parts.append(f"[0:a]atrim=start={ra:.3f}:end={rb:.3f},asetpts=PTS-STARTPTS[a{i}]")
            labels.append(f"[v{i}][a{i}]")
        else:
            labels.append(f"[v{i}]")
    if probe.audio_codec:
        parts.append(f"{''.join(labels)}concat=n={len(keep)}:v=1:a=1[vc][ac]")
    else:
        parts.append(f"{''.join(labels)}concat=n={len(keep)}:v=1:a=0[vc]")
        inputs += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        parts.append("[1:a]anull[ac]")

    vf = f"[vc]crop={crop.w}:{crop.h}:{crop.x}:{crop.y},scale={W}:{H}:flags=lanczos,setsar=1,fps={fps},format=yuv420p"
    if cfg["captions"].get("enabled", True):
        vf += f",ass={ass_path.as_posix()}"
    parts.append(vf + "[vout]")

    lufs = out_cfg.get("loudness_target_lufs", -14)
    parts.append(f"[ac]loudnorm=I={lufs}:TP=-1.5:LRA=11,aresample={out_cfg['audio_rate']}[voice]")
    music = _music_track(cfg.get("music", {}))
    if music:
        idx = 2 if not probe.audio_codec else 1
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
        "-t", f"{total:.3f}", "-movflags", "+faststart", "-map_metadata", "-1", str(output),
    ]
    media.run(cmd, timeout=3600)

    thumb = workdir / f"{name}.jpg"
    media.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{min(1.0, total / 2):.2f}", "-i", str(output),
               "-frames:v", "1", "-q:v", "3", str(thumb)], timeout=120)
    # ffmpeg corre como proceso hijo: el costo de CPU se aproxima por tiempo de reloj
    cpu = max(time.process_time() - t0, time.time() - wall0)
    return RenderResult(output, thumb, total, (end - start) - total, crop, cpu)
