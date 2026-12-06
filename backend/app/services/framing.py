"""Encuadre vertical 9:16 centrado en el rostro.

Si OpenCV está instalado, detecta rostros en fotogramas de muestra y usa la mediana de sus centros
(encuadre estable, sin saltos). Si no, centra la imagen. Si el original ya es vertical, no recorta.
"""
from __future__ import annotations

import logging
import statistics
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class Crop:
    w: int
    h: int
    x: int
    y: int
    face_found: bool


def _even(n: float) -> int:
    return max(2, int(n) // 2 * 2)


def face_center_x(path: Path, start: float, end: float, src_w: int, src_h: int, samples: int) -> float | None:
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    sw = 480
    sh = _even(sw * src_h / src_w)
    centers = []
    for i in range(samples):
        t = start + (end - start) * (i + 0.5) / samples
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
             "-vf", f"scale={sw}:{sh}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"],
            capture_output=True, timeout=60,
        )
        if len(proc.stdout) != sw * sh * 3:
            continue
        frame = np.frombuffer(proc.stdout, dtype=np.uint8).reshape(sh, sw, 3)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
        if len(faces):
            x, _, w, _ = max(faces, key=lambda f: f[2] * f[3])
            centers.append((x + w / 2) / sw)
    if not centers:
        return None
    return statistics.median(centers) * src_w


def compute_crop(path: Path, start: float, end: float, src_w: int, src_h: int,
                 out_w: int, out_h: int, use_faces: bool, samples: int = 12) -> Crop:
    target = out_w / out_h
    src_ratio = src_w / src_h
    if abs(src_ratio - target) < 0.01:
        return Crop(src_w, src_h, 0, 0, False)
    if src_ratio > target:  # más ancho que 9:16 (horizontal): se recorta a lo ancho
        cw, ch = _even(src_h * target), _even(src_h)
        cx = None
        if use_faces:
            try:
                cx = face_center_x(path, start, end, src_w, src_h, samples)
            except Exception as exc:  # noqa: BLE001 - el encuadre nunca debe romper el render
                log.warning("Detección de rostro falló: %s", exc)
        center = cx if cx is not None else src_w / 2
        x = int(min(max(center - cw / 2, 0), src_w - cw))
        return Crop(cw, ch, x // 2 * 2, 0, cx is not None)
    # más alto que 9:16: se recorta arriba/abajo, levemente hacia arriba (donde suele estar la cara)
    cw, ch = _even(src_w), _even(src_w / target)
    y = int((src_h - ch) * 0.4)
    return Crop(cw, ch, 0, y // 2 * 2, False)
