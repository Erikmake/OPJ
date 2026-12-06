"""Utilidades de FFmpeg / FFprobe."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class MediaError(RuntimeError):
    pass


def require_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            raise MediaError(f"{tool} no está instalado")


def run(cmd: list[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise MediaError(f"Falló {' '.join(cmd[:3])}…: {proc.stderr[-1500:]}")
    return proc


@dataclass
class ProbeResult:
    duration: float
    width: int | None
    height: int | None
    fps: float | None
    video_codec: str | None
    audio_codec: str | None
    pix_fmt: str | None
    rotation: int
    raw: dict

    @property
    def display_size(self) -> tuple[int | None, int | None]:
        if self.rotation in (90, 270) and self.width and self.height:
            return self.height, self.width
        return self.width, self.height


def _fps(rate: str | None) -> float | None:
    if not rate or rate == "0/0":
        return None
    num, _, den = rate.partition("/")
    return float(num) / float(den or 1)


def probe(path: Path) -> ProbeResult:
    try:
        proc = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], 120)
    except MediaError as exc:
        raise MediaError(f"Archivo dañado o no es un video: {exc}") from exc
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if v is None:
        raise MediaError("El archivo no contiene pista de video")
    duration = float(data.get("format", {}).get("duration") or v.get("duration") or 0)
    if duration <= 0:
        raise MediaError("Duración inválida")
    rotation = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = abs(int(sd["rotation"])) % 360
    if not rotation and v.get("tags", {}).get("rotate"):
        rotation = abs(int(v["tags"]["rotate"])) % 360
    return ProbeResult(
        duration=duration,
        width=v.get("width"),
        height=v.get("height"),
        fps=_fps(v.get("avg_frame_rate")) or _fps(v.get("r_frame_rate")),
        video_codec=v.get("codec_name"),
        audio_codec=a.get("codec_name") if a else None,
        pix_fmt=v.get("pix_fmt"),
        rotation=rotation,
        raw=data,
    )


_SIL_START = re.compile(r"silence_start: (-?[\d.]+)")
_SIL_END = re.compile(r"silence_end: (-?[\d.]+)")


def detect_silences(path: Path, start: float, end: float, noise_db: float, min_silence: float) -> list[tuple[float, float]]:
    """Silencios dentro de [start, end], en tiempos absolutos del archivo."""
    proc = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(path),
            "-vn", "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}", "-f", "null", "-",
        ],
        capture_output=True, text=True, timeout=600,
    )
    out = proc.stderr
    starts = [float(x) for x in _SIL_START.findall(out)]
    ends = [float(x) for x in _SIL_END.findall(out)]
    result = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else end - start
        result.append((max(0.0, s) + start, min(e + start, end)))
    return result


def gray_frame_stats(path: Path, t: float, w: int = 36, h: int = 64) -> tuple[float, float]:
    """Media y desviación de luminancia de un fotograma reducido (detección de negro/congelado)."""
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
         "-vf", f"scale={w}:{h}", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
        capture_output=True, timeout=120,
    )
    data = proc.stdout
    if not data:
        raise MediaError(f"No se pudo extraer fotograma en t={t:.2f}s")
    n = len(data)
    mean = sum(data) / n
    var = sum((b - mean) ** 2 for b in data) / n
    return mean, var ** 0.5


def measure_loudness(path: Path) -> float | None:
    """Loudness integrado (LUFS) con el filtro ebur128."""
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"],
        capture_output=True, text=True, timeout=600,
    )
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", proc.stderr)
    return float(m[-1]) if m else None
