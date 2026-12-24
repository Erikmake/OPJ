"""Encuadre vertical centrado en el rostro.

Con OpenCV se busca la cara en fotogramas de muestra de los tramos que se usan (mediana: encuadre estable, sin saltos).
El recorte la centra y, si se ve muy chica, acerca la imagen hasta un tope. Sin OpenCV o sin cara, recorte centrado.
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
    zoom: float = 1.0
    face_x: float = 0.5  # centro de la cara dentro del recorte (0–1)
    face_y: float = 0.28


def _even(n: float) -> int:
    return max(2, int(n) // 2 * 2)


def find_face(path: Path, spans: list[tuple[float, float]], src_w: int, src_h: int,
              samples: int) -> tuple[float, float, float] | None:
    """(centro x, centro y, alto) de la cara en píxeles del original, o None si no aparece con claridad."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    sw = 640 if src_w > src_h else 480
    sh = _even(sw * src_h / src_w)
    total = sum(b - a for a, b in spans)
    found = []
    for i in range(samples):
        left = total * (i + 0.5) / samples
        t = spans[0][0]
        for a, b in spans:
            if left <= b - a:
                t = a + left
                break
            left -= b - a
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
             "-vf", f"scale={sw}:{sh}", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"],
            capture_output=True, timeout=60,
        )
        if len(proc.stdout) != sw * sh * 3:
            continue
        frame = np.frombuffer(proc.stdout, dtype=np.uint8).reshape(sh, sw, 3)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(32, 32))
        if len(faces):
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            found.append(((x + w / 2) / sw * src_w, (y + h / 2) / sh * src_h, h / sh * src_h))
    if len(found) < max(1, samples / 3):  # muy pocas apariciones: puede ser un falso positivo
        return None
    return tuple(statistics.median(v) for v in zip(*found))


def compute_crop(path: Path, spans: list[tuple[float, float]], src_w: int, src_h: int, out_w: int, out_h: int,
                 cfg: dict) -> Crop:
    target = out_w / out_h
    if src_w / src_h > target:  # más ancho que la salida: se recorta a lo ancho
        cw, ch = src_h * target, float(src_h)
    else:
        cw, ch = float(src_w), src_w / target
    face = None
    if cfg.get("face_tracking", True):
        try:
            face = find_face(path, spans, src_w, src_h, int(cfg.get("sample_frames", 12)))
        except Exception as exc:  # noqa: BLE001 - el encuadre nunca debe romper el render
            log.warning("Detección de rostro falló: %s", exc)
    if face is None:
        w, h = min(_even(cw + 1), _even(src_w)), min(_even(ch + 1), _even(src_h))
        # sin cara: centrado a lo ancho y levemente hacia arriba a lo alto
        return Crop(w, h, int((src_w - w) / 2) // 2 * 2, int((src_h - h) * 0.4) // 2 * 2, False)
    fx, fy, fh = face
    zoom = min(max(float(cfg.get("face_height", 0.16)) / (fh / ch), 1.0), float(cfg.get("max_zoom", 1.3)))
    w, h = min(_even(cw / zoom + 1), _even(src_w)), min(_even(ch / zoom + 1), _even(src_h))
    x = int(min(max(fx - w / 2, 0), src_w - w)) // 2 * 2
    y = int(min(max(fy - h * float(cfg.get("face_y", 0.44)), 0), src_h - h)) // 2 * 2
    return Crop(w, h, x, y, True, round(zoom, 3), (fx - x) / w, (fy - y) / h)
