"""Estilos de video que elige el director (campo `style` del plan) y sus piezas: disposición, primeros planos de la cara
e imágenes para Remotion.

- `hablado`: la cara a pantalla completa, subtítulos grandes en mayúsculas y gráficos en la franja superior (el de siempre).
- `dinamico`: igual, pero con subtítulos limpios (minúsculas, 1–2 palabras, palabra clave con marcador) y primeros planos
  (`zooms`) de la cara para dar ritmo sin material extra.
- `demo`: un escenario arriba (capturas, imágenes, gráficos) y la cara en un marco abajo, con subtítulos limpios entre ambos.
  Necesita Remotion.
"""
from __future__ import annotations

import base64
import json
import subprocess
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass
class StylePlan:
    style: str
    captions_mode: str  # "karaoke" | "clean"
    captions_bottom: int
    captions_color: str
    layout: dict | None  # solo en demo: {"demo": True, "stage": {...}, "face": {...}, "bg": "#..."}
    per_chunk: int

    @property
    def demo(self) -> bool:
        return self.layout is not None


def resolve_style(style: str, captions: str | None, cfg: dict) -> StylePlan:
    """Parámetros de dibujo según el estilo. `captions` fuerza "karaoke" o "clean"; vacío = el que corresponde al estilo."""
    st = cfg.get("style", {})
    demo_cfg = st.get("demo", {})
    bottom = int(st.get("captions_bottom", 430))
    per = int(cfg.get("captions", {}).get("words_per_chunk", 3))
    mode = captions or ("karaoke" if style == "hablado" else "clean")
    color = "#fff"
    layout = None
    if style == "demo":
        stage, face = demo_cfg.get("stage", {}), demo_cfg.get("face", {})
        layout = {"demo": True, "bg": str(demo_cfg.get("background", "#EFE9DD")),
                  "stage": {k: int(stage.get(k, d)) for k, d in (("x", 60), ("y", 170), ("w", 960), ("h", 930))},
                  "face": {**{k: int(face.get(k, d)) for k, d in (("x", 60), ("y", 1250), ("w", 960), ("h", 540))},
                           "radius": int(face.get("radius", 44))}}
        bottom = int(demo_cfg.get("captions_bottom", 690))
        color = str(demo_cfg.get("captions_color", "#17151F"))
    if mode == "clean":
        per = int(st.get("clean_captions_chunk", 2))
    return StylePlan(style, mode, bottom, color, layout, per)


def zoom_expression(zooms: list[tuple[float, float, float]], ramp: float = 0.28) -> str:
    """Factor de zoom de la cara según el tiempo `t` (segundos del video final): 1 normal; entra y sale suave.

    `zooms` = [(inicio, fin, escala)]. El resultado es una expresión de FFmpeg (sin comillas)."""
    terms = []
    for a, b, scale in zooms:
        r = min(ramp, (b - a) / 2)
        terms.append(f"{scale - 1:.4f}*clip((t-{a:.3f})/{r:.3f},0,1)*clip(({b:.3f}-t)/{r:.3f},0,1)")
    return "1+" + "+".join(terms) if terms else "1"


def zoom_filter(expr: str, W: int, H: int) -> str:
    """Cadena de FFmpeg que acerca el cuadro según `expr` y recorta al tamaño original (ancla un poco arriba: la cara)."""
    z = f"({expr})"
    return (f"scale=w='trunc({W}*{z}/2)*2':h='trunc({H}*{z}/2)*2':eval=frame:flags=bilinear,"
            f"crop={W}:{H}:'(iw-{W})/2':'(ih-{H})*0.28'")


@lru_cache(maxsize=32)
def image_data(path: str, max_side: int = 1500) -> tuple[str, int, int]:
    """(data URL JPEG, ancho, alto) de una imagen, reducida para no pesar en Remotion."""
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "json", path], capture_output=True, text=True, timeout=60)
    info = json.loads(probe.stdout or "{}").get("streams", [{}])[0]
    w, h = int(info.get("width", 0)), int(info.get("height", 0))
    if not (w and h):
        raise ValueError(f"No se pudo leer la imagen {path}")
    k = min(1.0, max_side / max(w, h))
    ow, oh = max(2, int(w * k) // 2 * 2), max(2, int(h * k) // 2 * 2)
    proc = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-frames:v", "1", "-vf", f"scale={ow}:{oh}", "-q:v", "3",
                           "-f", "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True, timeout=120)
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError(f"No se pudo preparar la imagen {Path(path).name}")
    return "data:image/jpeg;base64," + base64.b64encode(proc.stdout).decode("ascii"), ow, oh


@lru_cache(maxsize=8)
def motion_frames(path: str, fps: int, seconds: float, max_side: int = 916) -> tuple[list[str], int, int]:
    """(cuadros JPEG como data URL, ancho, alto) de un clip mudo, para que Remotion lo dibuje en el escenario."""
    _, w, h = image_data(path, max_side)
    with tempfile.TemporaryDirectory(prefix="vbframes-") as tmp:
        proc = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-t", f"{seconds:.3f}", "-vf", f"fps={fps},scale={w}:{h}",
                               "-q:v", "4", f"{tmp}/%04d.jpg"], capture_output=True, timeout=120)
        files = sorted(Path(tmp).glob("*.jpg"))
        if proc.returncode != 0 or not files:
            raise ValueError(f"No se pudo preparar el clip {Path(path).name}")
        return ["data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode("ascii") for f in files], w, h
