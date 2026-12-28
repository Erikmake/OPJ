"""Estabilización de cámara en mano con vid.stab (filtros de FFmpeg `vidstabdetect` y `vidstabtransform`).

Primero se mide el movimiento de los tramos que se usan. Solo si hay temblor se corrige, con un acercamiento único
para todo el video (así no cambia el tamaño de la cara entre cortes) y con un tope para no perder imagen.
"""
from __future__ import annotations

import logging
import math
import re
import statistics
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.services import media
from app.services.audio_enhance import ffmpeg_has_filter

log = logging.getLogger(__name__)

_FRAME = re.compile(r"^Frame (\d+) \(List \d+ \[(.*)\]\)\s*$")
_MOTION = re.compile(r"\(LM (-?\d+) (-?\d+) ")


@dataclass
class Stabilization:
    shake: float           # temblor medido, en % del ancho del cuadro
    applied: bool = False
    zoom: float = 0.0      # acercamiento para esconder los bordes, en %
    transform: str = ""    # filtro de FFmpeg, con {trf} donde va el archivo de movimientos del tramo

    def report(self) -> dict:
        return {"shake": round(self.shake, 2), "applied": self.applied, "zoom_percent": round(self.zoom, 1)}


@lru_cache(maxsize=1)
def available() -> bool:
    return ffmpeg_has_filter("vidstabdetect") and ffmpeg_has_filter("vidstabtransform")


@lru_cache(maxsize=1)
def _ascii_option() -> str:
    """Las versiones nuevas escriben un archivo binario salvo que se pida texto; las antiguas no conocen la opción."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-h", "filter=vidstabdetect"], capture_output=True, text=True).stdout
    return ":fileformat=ascii" if "fileformat" in out else ""


def detect_filter(trf: Path) -> str:
    return f"vidstabdetect=shakiness=6:accuracy=12:result={trf.as_posix()}{_ascii_option()}"


def read_motion(trf: Path) -> list[tuple[float, float]]:
    """Movimiento de la cámara entre cuadros: la mediana de las zonas, para que no lo decida quien se mueve en la imagen."""
    out = []
    for line in trf.read_text(errors="replace").splitlines():
        m = _FRAME.match(line)
        if m:
            moves = [(int(x), int(y)) for x, y in _MOTION.findall(m.group(2))]
            out.append((statistics.median(x for x, _ in moves), statistics.median(y for _, y in moves)) if moves else (0.0, 0.0))
    return out


def deviations(motion: list[tuple[float, float]], radius: int) -> list[tuple[float, float]]:
    """Cuánto se aparta cada cuadro del recorrido suave de la cámara (promedio de `radius` cuadros a cada lado)."""
    axes = []
    for k in (0, 1):
        path, pos = [], 0.0
        for step in motion:
            pos += step[k]
            path.append(pos)
        dev = []
        for i, p in enumerate(path):
            r = min(radius, i, len(path) - 1 - i)  # ventana simétrica: un paneo parejo no cuenta como temblor
            dev.append(p - sum(path[i - r:i + r + 1]) / (2 * r + 1))
        axes.append(dev)
    return list(zip(*axes))


def decide(motions: list[list[tuple[float, float]]], width: int, height: int, fps: float, cfg: dict) -> Stabilization:
    radius = max(2, round(fps * float(cfg.get("smooth_seconds", 0.5))))
    dev = [d for m in motions for d in deviations(m, radius)]
    if not dev:
        return Stabilization(0.0)
    shake = 100 * math.sqrt(sum(x * x + y * y for x, y in dev) / len(dev)) / width
    if shake < float(cfg.get("min_shake", 0.4)):
        return Stabilization(shake)
    need = sorted(max(abs(x) / width, abs(y) / height) for x, y in dev)[int(0.98 * (len(dev) - 1))]
    zoom = min(max(200 * need * 1.1, 2.0), float(cfg.get("max_zoom_percent", 10)))
    shift = max(1, int(width * zoom / 200))  # lo que se puede mover la imagen sin mostrar el borde
    return Stabilization(shake, True, zoom, (
        f"vidstabtransform=input={{trf}}:smoothing={radius}:optalgo=gauss:optzoom=0:zoom={zoom:.2f}"
        f":maxshift={shift}:maxangle=0.035:crop=keep:interpol=bicubic"))


def analyze(inputs: list[str], chains: list[tuple[str, Path]], width: int, height: int, fps: float,
            cfg: dict) -> Stabilization | None:
    """Mide los tramos (`chains`: filtros que producen cada tramo y su archivo de movimientos) y decide si se corrige.
    None si está desactivada o no se pudo medir: el video sale sin estabilizar, nunca se cae la edición."""
    if not cfg.get("enabled", True) or not chains:
        return None
    if not available():
        log.warning("FFmpeg sin vid.stab: el video sale sin estabilizar")
        return None
    graph = ";".join(f"{chain},{detect_filter(trf)}[d{i}]" for i, (chain, trf) in enumerate(chains))
    outs = [x for i in range(len(chains)) for x in ("-map", f"[d{i}]", "-f", "null", "-")]
    try:
        media.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", graph, *outs], timeout=3600)
        return decide([read_motion(trf) for _, trf in chains], width, height, fps, cfg)
    except Exception as exc:  # noqa: BLE001 - la estabilización nunca debe romper el render
        log.warning("No se pudo medir el movimiento, el video sale sin estabilizar: %s", exc)
        return None
