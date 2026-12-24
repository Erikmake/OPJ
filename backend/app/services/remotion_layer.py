"""Capa de gráficos y subtítulos con Remotion: dibuja el gancho, los subtítulos y los gráficos como un video
transparente (VP9 con canal alfa) que FFmpeg pega sobre el video editado.

Remotion vive en `remotion/` (React + Chromium). Es opcional: si falta Node o las dependencias, `available()` es
falso y el programa usa los subtítulos y gráficos ASS de siempre (`overlays.py`, `captions.py`).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from app.config import REPO_ROOT
from app.services.captions import chunk_words

REMOTION_DIR = REPO_ROOT / "remotion"


class RemotionError(RuntimeError):
    pass


def available() -> bool:
    """Node instalado y `npm install` hecho en remotion/ (lo hace scripts/setup_editor.sh)."""
    return bool(shutil.which("node")) and (REMOTION_DIR / "node_modules" / "@remotion" / "renderer").exists()


def build_props(scene: dict, words: list, total: float, cfg: dict, plan=None, emphasis: list[str] | None = None,
                names: list[str] | None = None) -> dict:
    """Datos para la composición: palabras con tiempos del video final + escena (gancho, gráficos, tarjetas).
    `plan` (styles.StylePlan) trae el estilo elegido: subtítulos, posición y, en demo, la disposición."""
    cap = cfg.get("captions", {})
    style = cfg.get("style", {})
    captions = {"enabled": bool(cap.get("enabled", True)), "bottom": int(style.get("captions_bottom", 430)),
                "uppercase": bool(style.get("captions_uppercase", True)), "perChunk": int(cap.get("words_per_chunk", 3)),
                "mode": "karaoke"}
    layout = None
    if plan is not None:
        captions.update(bottom=plan.captions_bottom, perChunk=plan.per_chunk, mode=plan.captions_mode, color=plan.captions_color,
                        emphasis=list(emphasis or []), names=list(names or []))
        layout = plan.layout
        if layout:  # estilo demo: los gráficos se centran en el escenario
            from app.services.overlays import _estimated_height

            st = layout["stage"]
            for it in scene.get("items", []):
                if it["type"] != "image":
                    it["top"] = st["y"] + max(0, (st["h"] - _estimated_height(it)) // 2)
    captions["chunks"] = [len(c) for c in chunk_words(words, captions["perChunk"])]  # mismos bloques que en ASS
    return {
        "total": round(total, 3),
        "words": [[round(w.start, 3), round(w.end, 3), w.word] for w in words],
        "captions": captions,
        "layout": layout,
        **scene,
    }


def render_layer(scene: dict, words: list, total: float, out_path: Path, cfg: dict, timeout: int = 3600, plan=None,
                 emphasis: list[str] | None = None, names: list[str] | None = None) -> Path:
    """Renderiza la capa transparente en `out_path` (.webm). Lanza RemotionError si algo falla."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    props_path = out_path.with_suffix(".props.json")
    props_path.write_text(json.dumps(build_props(scene, words, total, cfg, plan, emphasis, names), ensure_ascii=False), encoding="utf-8")
    try:
        proc = subprocess.run(["node", "render.mjs", str(props_path.resolve()), str(out_path.resolve())],
                              cwd=REMOTION_DIR, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RemotionError(f"No se pudo ejecutar Remotion: {exc}") from exc
    if proc.returncode != 0 or not out_path.exists():
        raise RemotionError((proc.stderr or proc.stdout or "sin salida")[-800:])
    return out_path
