"""Materiales que sube la persona junto al video: audios grabados aparte e imágenes.

Los audios sirven para el gancho y para los tramos en que no sale la cara (se muestra una imagen o una tarjeta
mientras suena). Se transcriben una vez y la transcripción queda guardada junto a los archivos, para que el agente
los lea al escribir el plan y para que el render sincronice los subtítulos.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from app.services.transcription import Segment, make_transcriber

AUDIO_EXT = {".m4a", ".mp3", ".wav", ".aac", ".ogg", ".opus", ".flac", ".mp4", ".mov", ".webm", ".3gp", ".amr"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MOTION_EXT = {".mp4", ".mov", ".webm"}  # sin audio son clips mudos (p. ej. de `render3d`) y se usan como una imagen
CACHE_NAME = "transcripciones.json"


@dataclass
class AudioClip:
    name: str
    path: Path
    duration: float
    segments: list[Segment] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments).strip()

    @property
    def words(self) -> list:
        return [w for s in self.segments for w in s.words]


@dataclass
class AudioInsert:
    """Un audio aparte puesto en el video: `before_range` es el tramo del cuerpo antes del cual suena (None = abre el video)."""

    clip: AudioClip
    before_range: int | None
    card: dict = field(default_factory=dict)  # {image, kicker, text, highlight}
    image: Path | None = None


@dataclass
class MaterialLibrary:
    folder: Path
    audios: dict[str, AudioClip] = field(default_factory=dict)
    images: dict[str, Path] = field(default_factory=dict)

    def brief(self) -> str:
        """Texto para el agente: qué audios e imágenes hay y qué dicen."""
        lines = ["# Materiales subidos por la persona", ""]
        if not self.audios and not self.images:
            return ""
        for a in self.audios.values():
            lines.append(f"- Audio `{a.name}` ({a.duration:.1f} s): «{a.text}»")
        for name, path in self.images.items():
            kind = f"Clip mudo de {audio_duration(path):.1f} s (se usa como `image`)" if path and is_motion(path) else "Imagen"
            lines.append(f"- {kind} `{name}`" + (f" ({image_size(path)})" if path else ""))
        lines += ["", "Los audios van en el campo `audios` del clip y las imágenes como `overlays` de tipo `image` (ver el "
                  "formato de la respuesta). El nombre del archivo debe ser exactamente el indicado."]
        return "\n".join(lines) + "\n"


def image_size(path: Path) -> str:
    """«640×360 (horizontal)»: ayuda a elegir `fullscreen` (mejor vertical) o `card`."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0:s=x", str(path)], capture_output=True, text=True).stdout.strip()
    try:
        w, h = (int(x) for x in out.split("x"))
    except ValueError:
        return "tamaño desconocido"
    return f"{w}×{h}, " + ("vertical" if h > w else "horizontal" if w > h else "cuadrada")


def is_motion(path: str | Path) -> bool:
    """¿Es un clip mudo (se mueve) y no una imagen fija?"""
    return Path(path).suffix.lower() in MOTION_EXT


def has_audio_stream(path: Path) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True)
    return out.returncode != 0 or bool(out.stdout.strip())  # si no se puede leer, se trata como audio (como siempre)


def audio_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def _signature(path: Path) -> str:
    st = path.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def load_library(folder: str | Path, *, transcribe: bool = True) -> MaterialLibrary:
    """Lee la carpeta de materiales. Transcribe (y guarda en caché) los audios que aún no tienen transcripción."""
    folder = Path(folder)
    lib = MaterialLibrary(folder)
    if not folder.is_dir():
        return lib
    cache_path = folder / CACHE_NAME
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    transcriber = None
    changed = False
    for path in sorted(folder.iterdir()):
        ext = path.suffix.lower()
        if path.name.startswith(".") or path.name.endswith(".transcript.json") or path.name == CACHE_NAME:
            continue
        if ext in IMAGE_EXT or (ext in MOTION_EXT and not has_audio_stream(path)):
            lib.images[path.name] = path
        elif ext in AUDIO_EXT:
            sig = _signature(path)
            entry = cache.get(path.name)
            dur = audio_duration(path)
            if entry and entry.get("sig") == sig:
                segs = [Segment.from_dict(x) for x in entry["segments"]]
            elif transcribe:
                transcriber = transcriber or make_transcriber()
                segs = transcriber.transcribe(path, dur).segments
                cache[path.name] = {"sig": sig, "segments": [s.to_dict() for s in segs]}
                changed = True
            else:
                segs = []
            lib.audios[path.name] = AudioClip(path.name, path, dur, segs)
    if changed:
        cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return lib


_library: MaterialLibrary | None = None


def set_library(lib: MaterialLibrary | None) -> None:
    global _library
    _library = lib


def get_library() -> MaterialLibrary | None:
    return _library
