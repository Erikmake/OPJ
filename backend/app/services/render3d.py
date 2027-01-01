"""Escenas 3D con Blender, como material para el video (comando `render3d`).

Es una herramienta opcional que elige el director: el agente escribe una escena corta (ver scripts/blender/estudio.py) y
el resultado queda en la carpeta de materiales como un clip mudo (.mp4) o una imagen (.png), que el plan usa con un
gráfico `image`. Blender se instala solo la primera vez que hace falta (scripts/setup_blender.sh).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.config import REPO_ROOT

STUDIO = REPO_ROOT / "scripts" / "blender" / "estudio.py"
MAX_SECONDS = 6.0
# Tamaño según dónde va el clip: marco de arriba (`card`), escenario del estilo `demo` o pantalla completa (la mitad: se amplía al componer)
FORMATS = {"card": (900, 440), "demo": (916, 886), "fullscreen": (540, 960)}


class Render3DError(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("blender") is not None


def ensure_installed() -> None:
    if available():
        return
    proc = subprocess.run(["bash", str(REPO_ROOT / "scripts" / "setup_blender.sh")], capture_output=True, text=True, timeout=900)
    if proc.returncode != 0 or not available():
        raise Render3DError((proc.stderr or "No se pudo instalar Blender").strip())


def render(scene: Path, out: Path, *, fmt: str = "card", seconds: float = 3.0, fps: int = 30, samples: int | None = None,
           at: float | None = None, timeout: int = 3600) -> Path:
    """Renderiza la escena. Con salida .mp4 hace el clip completo; con .png, un solo cuadro (el segundo `at` o el final)."""
    scene, out = Path(scene), Path(out)
    if not scene.is_file():
        raise Render3DError(f"No existe la escena: {scene}")
    if out.suffix.lower() not in (".mp4", ".png"):
        raise Render3DError("La salida debe ser .mp4 (clip) o .png (un cuadro)")
    if not 0.5 <= seconds <= MAX_SECONDS:
        raise Render3DError(f"--seconds debe estar entre 0.5 y {MAX_SECONDS:g}: un apoyo 3D largo aburre y tarda mucho")
    total = max(1, round(seconds * fps))
    still = out.suffix.lower() == ".png"
    frames = [min(total, max(1, round((seconds if at is None else at) * fps)))] if still else list(range(1, total + 1))
    samples = samples or (64 if still else 16)  # en el clip, el grano que queda lo limpia FFmpeg comparando cuadros
    ensure_installed()
    w, h = FORMATS[fmt]
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vb3d-") as tmp:
        cfg = {"scene": str(scene.resolve()), "out": tmp, "width": w, "height": h, "seconds": seconds, "fps": fps,
               "samples": samples, "frames": frames}
        try:
            proc = subprocess.run(["blender", "--background", "--factory-startup", "--python-exit-code", "1",
                                   "--python", str(STUDIO), "--", json.dumps(cfg)], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Render3DError(f"No se pudo ejecutar Blender: {exc}") from exc
        made = sorted(Path(tmp).glob("*.png"))
        if proc.returncode != 0 or len(made) != len(frames):
            raise Render3DError("Blender no terminó la escena:\n" + (proc.stderr or proc.stdout or "sin salida").strip()[-1200:])
        if still:
            shutil.copyfile(made[0], out)
        else:
            enc = subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", f"{tmp}/%04d.png",
                                  "-vf", "hqdn3d=3:3:6:6", "-c:v", "libx264",
                                  "-crf", "14", "-pix_fmt", "yuv420p", str(out)], capture_output=True, text=True, timeout=600)
            if enc.returncode != 0:
                raise Render3DError(f"FFmpeg no pudo armar el clip: {enc.stderr[-500:]}")
    return out
