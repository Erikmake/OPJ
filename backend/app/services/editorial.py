"""Director ejecutivo + especialistas: decide de qué trata la grabación y qué fragmentos publicar.

La selección se basa en la transcripción. El modelo elige **rangos de segmentos** (no tiempos libres),
lo que garantiza que los cortes caigan en frases realmente dichas y que no se invente texto.

Proveedores:
- heuristic: sin IA, determinista y gratuito (pruebas y respaldo si la API falla).
- claude: Claude API (Anthropic) con salida estructurada validada.
- agente: el plan lo escribe el agente de Claude Code en una conversación (usa el plan del usuario, sin API);
  ver docs/EDITAR_DESDE_EL_CHAT.md.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ValidationError

from app.config import INSTRUCTIONS_DIR, directors_config, get_settings, video_config
from app.services import animations
from app.services.transcription import Segment


# ----------------------------------------------------------------------------- resultado
@dataclass
class PlatformCopy:
    title: str
    description: str
    hashtags: list[str]


@dataclass
class ClipProposal:
    first_segment: int
    last_segment: int
    hook: str
    topic: str
    hook_type: str
    narrative_structure: str
    reasoning: str
    copy: dict[str, PlatformCopy]  # por plataforma: tiktok / instagram
    # Un video puede unir varios tramos: [[primer_segmento, último_segmento], ...] en el orden original.
    # Vacío => un solo tramo [first_segment, last_segment].
    ranges: list[tuple[int, int]] = field(default_factory=list)
    hook_overlay: dict | None = None  # gancho en pantalla (primeros ~2 s): {text, kicker, highlight}
    overlays: list[dict] = field(default_factory=list)  # gráficos: stat | bars | list | label
    # Palabras que se quitan al inicio y al final de cada tramo (mismo largo que `ranges`): (al_inicio, al_final).
    trims: list[tuple[int, int]] = field(default_factory=list)
    # Gancho hablado: una frase corta (~2 s) de cualquier parte de la grabación que se pone ANTES del video:
    # {segment, drop_start_words, drop_end_words}. Después el video parte desde el principio de la idea.
    hook_clip: dict | None = None
    # Audios grabados aparte por la persona: [{file, at_segment (None = abren el video), card}]
    audios: list[dict] = field(default_factory=list)
    # Estilo del video (lo elige el director): hablado | dinamico | demo (ver manual de ganchos, sección «Estilos»).
    style: str = "hablado"
    # Primeros planos de la cara: [{at_segment, at_word, seconds, scale}] (solo hablado y dinamico).
    zooms: list[dict] = field(default_factory=list)
    # Subtítulos del modo limpio: palabras con marcador amarillo y nombres propios en cursiva serif.
    emphasis: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    voice_only: bool = False  # solo suenan los `audios` (animado, sin cara); `ranges` dice en qué partes se basan
    captions: str = ""  # "" = según el estilo; "karaoke" (mayúsculas grandes) o "clean" (minúsculas, 1–2 palabras)
    card: str = ""  # código de la ficha del guionista que se grabó en este clip (p. ej. «G-20261210-07»)

    def segment_ranges(self) -> list[tuple[int, int]]:
        return list(self.ranges) or [(self.first_segment, self.last_segment)]

    def range_trims(self) -> list[tuple[int, int]]:
        n = len(self.segment_ranges())
        return list(self.trims)[:n] + [(0, 0)] * (n - len(self.trims))


# ----------------------------------------------------------------------------- recorte por palabra y reglas del gancho
# Palabras con las que NO puede empezar un gancho hablado: conectores, saludos, relleno y dudas.
_HOOK_BAD_FIRST = {
    "ya", "entonces", "y", "e", "pero", "porque", "pues", "o", "u", "así", "asi", "además", "ademas", "aunque", "también",
    "tambien", "bueno", "buenos", "buenas", "hola", "eh", "este", "osea", "ahora", "luego", "después", "despues", "igual",
    "claro", "bien", "ok", "okay", "como", "quizás", "quizas", "creo", "supongo", "sino", "mm", "mmm", "ah", "oh"}
_HOOK_BAD_PAIRS = {("a", "ver"), ("tal", "vez"), ("por", "eso"), ("es", "que"), ("lo", "que"), ("la", "verdad")}
# Palabras con las que no puede empezar el cuerpo del video (se permiten saludos): solo conectores y dudas.
_BODY_BAD_FIRST = _HOOK_BAD_FIRST - {"hola", "buenos", "buenas", "bueno", "ok", "okay", "claro", "bien", "ah", "oh", "mm", "mmm"}


def _norm_word(w: str) -> str:
    return w.strip().strip(".,;:!?¡¿…\"'()«»-–—").lower()


def trimmed_words(seg: Segment, drop_start: int, drop_end: int) -> list:
    """Palabras del segmento después de quitar `drop_start` del inicio y `drop_end` del final."""
    words = list(seg.words)
    return words[drop_start:len(words) - drop_end if drop_end else None]


def trimmed_bounds(seg: Segment, drop_start: int = 0, drop_end: int = 0) -> tuple[float, float]:
    """Inicio y fin (segundos) del segmento sin las palabras recortadas; sin marcas por palabra, el segmento entero."""
    kept = trimmed_words(seg, drop_start, drop_end)
    if not seg.words or not kept:
        return seg.start, seg.end
    return kept[0].start, kept[-1].end


def bad_start(words: list, *, hook: bool) -> str | None:
    """Devuelve la palabra (o par) prohibida con la que empieza la frase, o None si empieza bien."""
    if not words:
        return None
    first = _norm_word(words[0].word)
    bad = _HOOK_BAD_FIRST if hook else _BODY_BAD_FIRST
    if first in bad:
        return first
    if hook and len(words) > 1 and (first, _norm_word(words[1].word)) in _HOOK_BAD_PAIRS:
        return f"{first} {_norm_word(words[1].word)}"
    return None


@dataclass
class EditorialPlan:
    director: str
    subject: str
    central_idea: str
    target_audience: str
    hook: str
    editorial_decision: str  # publish | discard
    reasoning: str
    clips: list[ClipProposal] = field(default_factory=list)
    provider: str = ""
    corrections: list[dict] = field(default_factory=list)  # transcripción: [{segment, word, count, text}]
    usage: dict = field(default_factory=dict)  # tokens para registro de costos


class EditorialProvider(Protocol):
    name: str

    def plan(self, segments: list[Segment], duration: float) -> EditorialPlan: ...


# ----------------------------------------------------------------------------- instrucciones
def read_instruction(filename: str) -> str:
    path = INSTRUCTIONS_DIR / filename
    return path.read_text(encoding="utf-8") if path.exists() else ""


def director_names() -> list[str]:
    return list(directors_config().get("directors", {}).keys())


def prompt_bundle() -> dict[str, str]:
    """Texto completo de instrucciones por director (para versionar en prompt_versions)."""
    cfg = directors_config()
    bundle = {"ejecutivo": read_instruction(cfg["executive"]["instructions"])}
    for key, d in cfg.get("directors", {}).items():
        bundle[key] = read_instruction(d["instructions"])
    bundle["manual_de_voz"] = read_instruction(cfg.get("voice_manual", "manual_de_voz.md"))
    bundle["manual_edicion"] = read_instruction(cfg.get("editing_manual", "manual_edicion.md"))
    bundle["manual_ganchos"] = read_instruction(cfg.get("visual_manual", "manual_ganchos_y_graficos.md"))
    bundle["linea_editorial"] = read_instruction(cfg.get("editorial_line", "linea_editorial.md"))
    bundle["historias"] = read_instruction(cfg.get("stories", "historias.md"))
    bundle["preferencias"] = read_instruction(cfg.get("preferences", "preferencias.md"))
    return bundle


# Partes del paquete que no son especialistas (manuales y contexto compartido).
SHARED_PARTS = ("ejecutivo", "manual_de_voz", "manual_edicion", "manual_ganchos", "linea_editorial", "historias", "preferencias")


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# ----------------------------------------------------------------------------- heurístico
def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


HOOK_PATTERNS = [
    ("pregunta", re.compile(r"\?")),
    ("error_comun", re.compile(r"\b(error|equivoc|nadie te dice|mito)\b")),
    ("cifra", re.compile(r"\d")),
    ("historia", re.compile(r"\b(fui|vi|me paso|me encontre|ayer|hoy)\b")),
    ("opinion", re.compile(r"\b(creo|pienso|para mi|la verdad)\b")),
]


def classify_hook(text: str) -> str:
    t = _norm(text)
    for name, pat in HOOK_PATTERNS:
        if pat.search(t):
            return name
    return "afirmacion"


class HeuristicEditorial:
    name = "heuristic"

    def _director_scores(self, text: str) -> dict[str, int]:
        t = _norm(text)
        scores = {}
        for key, d in directors_config().get("directors", {}).items():
            scores[key] = sum(t.count(_norm(k)) for k in d.get("keywords", []))
        return scores

    def plan(self, segments: list[Segment], duration: float) -> EditorialPlan:
        full = " ".join(s.text for s in segments)
        cfg = video_config()["clips"]
        if len(full.split()) < 15:
            return EditorialPlan("observador", "", "", "", "", "discard",
                                 "La grabación no contiene suficiente discurso para un video.", provider=self.name)
        scores = self._director_scores(full)
        director = max(scores, key=lambda k: scores[k]) if any(scores.values()) else "observador"
        dcfg = directors_config()["directors"][director]

        # Ventanas codiciosas de segmentos consecutivos que no superen max_duration
        clips: list[ClipProposal] = []
        i = 0
        while i < len(segments) and len(clips) < cfg["max_clips_per_recording"]:
            j = i
            while j + 1 < len(segments) and segments[j + 1].end - segments[i].start <= cfg["target_max"]:
                j += 1
            span = segments[j].end - segments[i].start
            if span >= cfg["min_duration"]:
                hook = segments[i].text.strip()
                title = hook if len(hook) <= 70 else hook[:67].rsplit(" ", 1)[0] + "…"
                desc = " ".join(s.text for s in segments[i:j + 1])
                desc = desc if len(desc) <= 200 else desc[:197].rsplit(" ", 1)[0] + "…"
                copy = PlatformCopy(title, desc, list(dcfg.get("hashtags", [])))
                clips.append(ClipProposal(
                    first_segment=i, last_segment=j, hook=hook, topic=director,
                    hook_type=classify_hook(hook), narrative_structure="lineal",
                    reasoning="Ventana continua con la mayor duración posible dentro del objetivo.",
                    copy={"tiktok": copy, "instagram": copy},
                    hook_overlay={"text": " ".join(hook.split()[:7]).rstrip(".,;:"), "kicker": dcfg.get("name", "")},
                ))
            i = j + 1
        return EditorialPlan(
            director=director,
            subject=dcfg.get("name", director),
            central_idea=segments[0].text.strip() if segments else "",
            target_audience="General",
            hook=clips[0].hook if clips else "",
            editorial_decision="publish" if clips else "discard",
            reasoning=f"Clasificación por palabras clave: {scores}",
            clips=clips,
            provider=self.name,
        )


# ----------------------------------------------------------------------------- Claude
class _CopyModel(BaseModel):
    title: str
    description: str
    hashtags: list[str]


class _HookModel(BaseModel):
    text: str  # frase corta y fuerte que se ve los primeros 2 s (idealmente con una cifra)
    kicker: str = ""  # tema en 2–3 palabras sobre el gancho (opcional)
    highlight: str = ""  # palabra o cifra del texto que se pinta de color


class _BarModel(BaseModel):
    label: str
    value: float
    display: str = ""  # texto a mostrar (p. ej. "50 %"); si falta se muestra el valor


class _SideModel(BaseModel):
    label: str = ""
    value: str = ""


class _OverlayModel(BaseModel):
    type: str  # stat | bars | list | label | counter | compare | image | cta | flow | timeline | ring | icon | map
    at_segment: int  # el gráfico aparece cuando empieza este segmento (debe estar dentro de los tramos elegidos)
    at_word: int = 0  # palabra del segmento en la que entra (0 = al inicio del segmento); sincroniza con lo que se dice
    seconds: float = 0.0  # duración en pantalla; 0 = automática
    title: str = ""
    text: str = ""  # label
    value: str = ""  # stat: la cifra grande
    label: str = ""  # stat: qué significa la cifra
    items: list[str] = []  # list: hasta 4 puntos
    bars: list[_BarModel] = []  # bars: hasta 4 barras
    prefix: str = ""  # counter: antes de la cifra («$»)
    suffix: str = ""  # counter: después de la cifra («millones», «%»)
    left: _SideModel | None = None  # compare: lado A
    right: _SideModel | None = None  # compare: lado B
    file: str = ""  # image: archivo de la carpeta de materiales
    mode: str = "fullscreen"  # image: fullscreen (tapa la cara, sigue tu audio) | card (marco arriba, la cara se ve)
    motion: str = "zoom_in"  # image: zoom_in | zoom_out | pan | none
    callout: list[float] = []  # image (estilo demo): [x, y, ancho, alto] entre 0 y 1; recuadro amarillo que resalta esa zona
    meta: str = ""  # cta: dato corto bajo el título (p. ej. «14:22»); solo si la persona lo dijo
    icon: str = ""  # icon: el ícono; también adorna stat y counter a pantalla completa
    icons: list[str] = []  # flow: un ícono por paso (opcional)
    points: list[_SideModel] = []  # timeline: 2 a 4 hitos (`value` = cuándo, `label` = qué pasa)
    places: list[str] = []  # map: ciudades que se nombraron (config/mapa.yaml); vacío = todo Chile
    full: bool = False  # a pantalla completa: tapa la cara con una transición y sigue tu audio


class _ZoomModel(BaseModel):
    at_segment: int
    at_word: int = 0  # palabra del segmento en la que empieza el primer plano
    seconds: float = 2.5
    scale: float = 1.18  # 1.1–1.35


class _HookClipModel(BaseModel):
    segment: int  # segmento de donde sale la frase del gancho (puede ser de cualquier parte de la grabación)
    drop_start_words: int = 0  # palabras que se quitan al inicio del segmento (p. ej. «Ya que»)
    drop_end_words: int = 0  # palabras que se quitan al final


class _SceneModel(_OverlayModel):
    """Animación a pantalla completa mientras suena un audio aparte. `at_word` cuenta las palabras de ese audio."""

    at_segment: int = 0  # no se usa


class _CardModel(BaseModel):
    """Lo que se ve mientras suena un audio aparte (no sale la cara): imagen de fondo y/o texto grande."""

    image: str = ""  # nombre de un archivo de la carpeta de materiales (opcional)
    kicker: str = ""
    text: str = ""
    highlight: str = ""
    scenes: list[_SceneModel] = []  # animaciones que se suceden mientras suena el audio (en vez del texto quieto)


class _AudioModel(BaseModel):
    file: str  # nombre exacto del audio en la carpeta de materiales
    at_segment: int | None = None  # None = abre el video (es el gancho); N = suena antes del tramo que empieza en el segmento N
    card: _CardModel = _CardModel()


class _ClipModel(BaseModel):
    first_segment: int
    last_segment: int
    # tramos del cuerpo del video, en orden: [primer, último] o [primer, último, quitar_al_inicio, quitar_al_final]
    ranges: list[list[int]] = []
    hook_clip: _HookClipModel | None = None
    audios: list[_AudioModel] = []
    hook_overlay: _HookModel
    overlays: list[_OverlayModel] = []
    voice_only: bool = False  # video animado narrado solo con `audios` (sin cara); cada tramo de `ranges` tiene su audio
    style: str = "hablado"  # hablado | dinamico | demo: lo elige el director según la grabación y el material
    zooms: list[_ZoomModel] = []
    emphasis: list[str] = []  # subtítulos limpios: palabras con marcador amarillo («gratis», «tutorial»)
    names: list[str] = []  # subtítulos limpios: nombres propios en cursiva serif («Claude», «AutoCAD»)
    captions: str = ""  # "" = según el estilo (hablado: karaoke; dinamico y demo: clean); o fuerza "karaoke" / "clean"
    card: str = ""  # código de la ficha del guionista que se grabó (si la hay)
    hook: str
    topic: str
    hook_type: str
    narrative_structure: str
    reasoning: str
    tiktok: _CopyModel
    instagram: _CopyModel


class _CorrectionModel(BaseModel):
    """Palabras mal transcritas: cambia lo que se lee en los subtítulos, nunca lo que se oye."""

    segment: int
    word: int  # primera palabra a corregir (desde 0)
    count: int = 1  # cuántas palabras de la transcripción se reemplazan
    text: str


class _PlanModel(BaseModel):
    director: str
    subject: str
    central_idea: str
    target_audience: str
    hook: str
    editorial_decision: str
    reasoning: str
    clips: list[_ClipModel]
    corrections: list[_CorrectionModel] = []


def system_prompt() -> str:
    """Instrucciones completas del equipo editorial (las mismas para la API y para el agente del chat)."""
    b = prompt_bundle()
    specialists = "\n\n".join(f"## Especialista `{k}`\n{v}" for k, v in b.items() if k not in SHARED_PARTS)
    vcfg = video_config()
    cfg = vcfg["clips"]
    max_speed = float(vcfg.get("speed", {}).get("max", 1.0)) if vcfg.get("speed", {}).get("enabled", True) else 1.0
    return (
        "Eres el equipo editorial de VideoBrain: un director ejecutivo y sus especialistas.\n\n"
        f"# Director ejecutivo\n{b['ejecutivo']}\n\n{specialists}\n\n"
        f"# Manual de voz\n{b['manual_de_voz']}\n\n# Manual de edición\n{b['manual_edicion']}\n\n"
        f"# Manual de ganchos y gráficos\n{b['manual_ganchos']}\n\n"
        f"# Línea editorial (personaje, temas y límites)\n{b['linea_editorial']}\n\n"
        "# Banco de historias de quien habla (contexto: sirve para entender la grabación, no para agregar frases "
        f"que no dijo; las cifras del video salen de la transcripción)\n{b['historias']}\n\n"
        f"{b['preferencias']}\n\n"
        "# Formato de la respuesta\n"
        f"- `director` debe ser uno de: {', '.join(director_names())}.\n"
        "- `editorial_decision`: `publish` si hay al menos un video publicable, si no `discard` (y `clips` vacío).\n"
        f"- Por defecto produce **un solo clip** (máximo {cfg['max_clips_per_recording']}): ese clip une los mejores tramos "
        "de la grabación en su orden original.\n"
        "- `ranges`: tramos del cuerpo `[primer_segmento, último_segmento]` (inclusivos), en orden creciente y sin solaparse. "
        "Para recortar palabras usa `[primero, último, quitar_al_inicio, quitar_al_final]` (p. ej. `[4, 5, 2, 0]` quita «Ya que»). "
        "`first_segment` y `last_segment` son el primer y el último segmento de todo el cuerpo.\n"
        "- `hook_clip` (gancho hablado, obligatorio salvo que el cuerpo mismo abra con la afirmación fuerte): "
        "`{\"segment\": N, \"drop_start_words\": a, \"drop_end_words\": b}`. Es una frase de 1–4 s (~2 s) de **cualquier parte** de la "
        "grabación que se pone antes del video; después el cuerpo parte desde el principio de la idea, como si nada. "
        "Debe ser una afirmación completa que se entienda sola. **Nunca empieza** con conectores (ya que, entonces, y, pero, "
        "porque, o sea, así que), saludos (hola, buenos días), relleno (eh, a ver, bueno) ni dudas (creo que, quizás): "
        "recórtalas con `drop_start_words`. No puede ser el mismo inicio del cuerpo.\n"
        f"- Duración: suma de los tramos idealmente entre {cfg['target_min']} y {int(cfg['max_duration'] * max_speed)} s de "
        f"material (el programa acelera hasta {max_speed}×, así el video final queda entre {cfg['target_min']} y "
        f"{cfg['max_duration']} s). Nunca más de {int(cfg['max_duration'] * max_speed)} s de material, mínimo {cfg['min_duration']} s.\n"
        "- `audios` (opcional): audios que la persona grabó aparte (están listados en «Materiales subidos»). "
        "`{\"file\": \"gancho.m4a\", \"at_segment\": null, \"card\": {\"image\": \"mapa.jpg\", \"text\": \"…\"}}`. "
        "`at_segment: null` = abre el video: es el gancho hablado y reemplaza a `hook_clip` (no uses los dos); su tarjeta "
        "muestra el `hook_overlay`. Un número N = el audio suena justo antes del tramo de `ranges` que empieza en el segmento N, "
        "con la tarjeta (`card.text` y/o `card.image`) a pantalla completa: **mientras suena un audio aparte no sale la cara**. "
        "`voice_only: true` hace un video animado sin cara: solo suenan los audios (uno que abre y uno por cada tramo de `ranges`), con `card.scenes`; "
        "úsalo solo si la persona lo pide. "
        "Usa solo audios que existan, con el nombre exacto; el gancho en audio sigue las mismas reglas de inicio.\n"
        "- `hook_overlay` es **obligatorio**: el gancho en pantalla de los primeros 2 s (`text` de ~7 palabras, `highlight`, `kicker`) "
        "y debe decir lo mismo que el gancho hablado.\n"
        "- `overlays`: 3–6 gráficos con `at_segment` dentro de los tramos elegidos: `stat`, `bars`, `list`, `label`, "
        "`counter` (cifra que sube animada: `value` numérico + `prefix`/`suffix`/`label`), `compare` (`left` y `right` con `value` y `label`) e "
        "`image` (una imagen subida: `file`, `mode` fullscreen = tapa la cara y sigue tu audio, o card = marco arriba con la cara visible; "
        "`motion` zoom_in/zoom_out/pan/none; `text` = pie de foto). Solo cifras que la persona dijo.\n"
        "`image` también puede llevar `callout` ([x, y, ancho, alto] entre 0 y 1; solo `demo`) y `cta` es el cierre (`title`, `text`, "
        "`file` opcional, `meta` opcional). Cada gráfico admite `at_word` (palabra del segmento en la que entra, desde 0).\n"
        "Animaciones nuevas: `flow` (proceso: `items` 2–4 pasos, `icons` opcional), `timeline` (`points` 2–4 con `value` = cuándo y `label`), "
        "`ring` (`value` 0–100 y `label`), `icon` (`icon` + `text`) y `map` (Chile: `places` nombrados o vacío, `value`, `label`; pide `full`). "
        "`\"full\": true` muestra cualquiera a pantalla completa con transición (tapa la cara, sigue la voz; máx. "
        f"{animations.MAX_FULL}). En un audio aparte, `card.scenes` es una lista de estas animaciones que se suceden mientras suena "
        "(`at_word` = palabra del audio en que entra cada una). Cuándo usar cada una: manual de ganchos y gráficos, sección 3c. "
        f"Íconos: {', '.join(animations.icon_names())}. Lugares del mapa: {', '.join(animations.places())}.\n"
        "- `style`: `hablado` (por defecto: cara completa, subtítulos grandes), `dinamico` (cara completa con subtítulos limpios, "
        "`zooms` = primeros planos `[{\"at_segment\": N, \"at_word\": k, \"seconds\": 2.5, \"scale\": 1.18}]`, `emphasis` = palabras con marcador "
        "y `names` = nombres propios en cursiva) o `demo` (escenario con capturas e imágenes arriba y la cara en un marco abajo; sin `zooms`). "
        "Elige el estilo según el contenido (manual de ganchos y gráficos, sección 4) y dilo en `reasoning`.\n"
        "- `hook` es la frase literal del gancho hablado (la del `hook_clip`, ya recortada).\n"
        "- `hook_type`: pregunta | error_comun | cifra | historia | opinion | afirmacion.\n"
        "- `narrative_structure`: problema_solucion | historia | lista | opinion | explicacion.\n"
        "- `corrections` (al nivel de `clips`): palabras mal transcritas dentro de los tramos elegidos, "
        "`[{\"segment\": N, \"word\": k, \"count\": 2, \"text\": \"idea de negocio\"}]` (`word` desde 0; `count` = cuántas palabras "
        "se reemplazan). Solo cambia lo que se lee: escribe lo que la persona dijo de verdad, nunca una versión mejorada. "
        "Si no estás seguro de lo que dijo (sobre todo una cifra), no lo corrijas: evita ese tramo o avísalo en `reasoning`. "
        "`drop_*_words` y `at_word` siguen usando la numeración original.\n"
        "- Títulos, descripciones y hashtags en español, siguiendo el manual de voz; adapta el tono a cada plataforma."
    )


def format_segments(segments: list[Segment], duration: float) -> str:
    lines = [f"[{i}] ({s.start:.1f}–{s.end:.1f}s) {s.text.strip()}" for i, s in enumerate(segments)]
    return f"Duración total: {duration:.1f} s. Transcripción por segmentos:\n\n" + "\n".join(lines)


def _to_plan(p: _PlanModel, provider: str, usage: dict) -> EditorialPlan:
    clips = []
    for c in p.clips:
        ranges = [(int(r[0]), int(r[1])) for r in c.ranges if len(r) in (2, 4)]
        trims = [(int(r[2]), int(r[3])) if len(r) == 4 else (0, 0) for r in c.ranges if len(r) in (2, 4)]
        first, last = (ranges[0][0], ranges[-1][1]) if ranges else (c.first_segment, c.last_segment)
        clips.append(ClipProposal(
            first, last, c.hook, c.topic, c.hook_type, c.narrative_structure, c.reasoning,
            {"tiktok": PlatformCopy(**c.tiktok.model_dump()), "instagram": PlatformCopy(**c.instagram.model_dump())},
            ranges=ranges, hook_overlay=c.hook_overlay.model_dump(),
            overlays=[o.model_dump() for o in c.overlays], trims=trims,
            hook_clip=c.hook_clip.model_dump() if c.hook_clip else None,
            audios=[a.model_dump() for a in c.audios],
            style=c.style, zooms=[z.model_dump() for z in c.zooms], emphasis=list(c.emphasis), names=list(c.names),
            captions=c.captions, card=c.card, voice_only=c.voice_only,
        ))
    director = p.director if p.director in director_names() else "observador"
    return EditorialPlan(director, p.subject, p.central_idea, p.target_audience, p.hook,
                         p.editorial_decision, p.reasoning, clips, provider,
                         [c.model_dump() for c in p.corrections], usage)


class ClaudeEditorial:
    name = "claude"

    def __init__(self, model: str, effort: str):
        import anthropic

        self.client = anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno
        self.model = model
        self.effort = effort

    def plan(self, segments: list[Segment], duration: float) -> EditorialPlan:
        """El plan pasa por las mismas reglas que el del chat. Si no las cumple, se pide una corrección (una sola vez)."""
        base = format_segments(segments, duration) + "\n\n" + animations.advice(segments) + (
            "\nNo hay materiales subidos: no uses `audios`, gráficos de tipo `image` ni el estilo `demo`.")
        user, usage = base, {"input_tokens": 0, "output_tokens": 0}
        for attempt in (1, 2):
            response = self._ask(user)
            usage = {"model": response.model, "input_tokens": usage["input_tokens"] + response.usage.input_tokens,
                     "output_tokens": usage["output_tokens"] + response.usage.output_tokens}
            p: _PlanModel = response.parsed_output
            try:
                validate_clip_models(p.clips, len(segments), segments)
                validate_corrections(p.corrections, segments)
                return _to_plan(p, self.name, usage)
            except PlanFileError as exc:
                if attempt == 2:
                    raise RuntimeError(f"El plan de Claude no cumple las reglas de edición: {exc}") from exc
                user = (f"{base}\n\n# Tu plan anterior\n{p.model_dump_json()}\n\n# Error que hay que corregir\n{exc}\n\n"
                        "Devuelve el plan completo corregido.")
        raise AssertionError("inalcanzable")

    def _ask(self, user: str):
        import anthropic

        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": self.effort},
                system=system_prompt(),
                messages=[{"role": "user", "content": user}],
                output_format=_PlanModel,
            )
        except anthropic.RateLimitError as exc:
            raise RuntimeError("Límite de uso de la API de Claude; se reintentará más tarde") from exc
        except anthropic.APIStatusError as exc:
            raise RuntimeError(f"Error de la API de Claude ({exc.status_code}): {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise RuntimeError("Sin conexión con la API de Claude") from exc

        if response.stop_reason == "refusal":
            raise RuntimeError("El modelo rechazó la solicitud; revisar la grabación manualmente")
        return response


# ----------------------------------------------------------------------------- agente (chat de Claude Code)
class PlanFileError(ValueError):
    pass


def _check_hook_words(k: int, where: str, words: list, *, hook: bool) -> None:
    bad = bad_start(words, hook=hook)
    if bad:
        shown = " ".join(w.word for w in words[:6])
        raise PlanFileError(
            f"Clip {k}: {where} empieza con «{bad}» («{shown}…»). Un gancho empieza con una afirmación completa "
            "(lugar, cifra o sujeto + verbo), nunca con conectores, saludos ni dudas. Quita esas palabras con "
            "`drop_start_words` o elige otra frase.")


VIDEO_STYLES = ("hablado", "dinamico", "demo")
OVERLAY_TYPES = ("stat", "bars", "list", "label", "counter", "compare", "image", "cta", *animations.NEW_TYPES)


def _is_empty(o: _OverlayModel) -> bool:
    return ((o.type == "stat" and not o.value) or (o.type == "bars" and not o.bars)
            or (o.type == "list" and not o.items) or (o.type == "label" and not o.text))


def _validate_scenes(k: int, a: _AudioModel, clip) -> None:
    """Animaciones que se ven mientras suena un audio aparte."""
    if not a.card.scenes:
        return
    where = f"Clip {k}: las `scenes` del audio `{a.file}`"
    if a.at_segment is None:
        raise PlanFileError(f"{where} no se usan en el audio que abre el video: ahí se ve el `hook_overlay`")
    if len(a.card.scenes) > 6:
        raise PlanFileError(f"{where} admiten hasta 6 animaciones")
    words, last = len(clip.words), -1
    for s in a.card.scenes:
        if s.type not in OVERLAY_TYPES or s.type in ("image", "cta"):
            raise PlanFileError(f"{where} no admiten `{s.type}` (las imágenes van en `card.image`)")
        if _is_empty(s) or len(s.items) > 4 or len(s.bars) > 4:
            raise PlanFileError(f"{where}: `{s.type}` no tiene contenido o pasa de 4 elementos")
        if not last < s.at_word < max(1, words):
            raise PlanFileError(f"{where}: `at_word` debe ir en aumento y ser menor que {words} (palabras del audio)")
        last = s.at_word
        _validate_new_overlay(k, s.model_copy(update={"full": True}), None)


def _validate_new_overlay(k: int, o: _OverlayModel, library, style: str = "hablado") -> None:
    """Gráficos animados (counter, compare) e imágenes subidas por la persona (image)."""
    where = f"`{o.type}` en el segmento {o.at_segment}"
    issue = animations.problem(o.model_dump())
    if issue:
        raise PlanFileError(f"Clip {k}: el gráfico {where}: {issue}")
    if o.full and (o.type in ("image", "cta") or style == "demo"):
        raise PlanFileError(f"Clip {k}: `full` no se usa con `{o.type}` en el estilo `{style}` (en `demo` el escenario ya es grande; "
                            "las imágenes usan `mode: fullscreen`)")
    if o.type == "map" and not o.full and style != "demo":
        raise PlanFileError(f"Clip {k}: el mapa no cabe en la franja de arriba: usa `\"full\": true` o el estilo `demo`")
    if o.type == "counter":
        from app.services.overlays import parse_number

        if parse_number(o.value) is None:
            raise PlanFileError(f"Clip {k}: el gráfico {where} necesita `value` numérico (p. ej. \"250\" o \"1.000\"); "
                                "el texto va en `prefix`, `suffix` y `label`")
    elif o.type == "compare":
        if not (o.left and o.right and o.left.value.strip() and o.right.value.strip()):
            raise PlanFileError(f"Clip {k}: el gráfico {where} necesita `left` y `right`, cada uno con `value` (y `label`)")
    elif o.type == "image":
        if library is None:
            raise PlanFileError(f"Clip {k}: usa una imagen pero no se indicó la carpeta de materiales (`--material`)")
        if o.file not in library.images:
            have = ", ".join(library.images) or "ninguna"
            raise PlanFileError(f"Clip {k}: la imagen `{o.file}` ({where}) no está en la carpeta de materiales (hay: {have})")
        if o.mode not in ("fullscreen", "card"):
            raise PlanFileError(f"Clip {k}: `mode` de la imagen debe ser `fullscreen` o `card`, no `{o.mode}`")
        if o.motion not in ("zoom_in", "zoom_out", "pan", "none"):
            raise PlanFileError(f"Clip {k}: `motion` de la imagen debe ser zoom_in, zoom_out, pan o none, no `{o.motion}`")
        if o.callout:
            if style != "demo":
                raise PlanFileError(f"Clip {k}: `callout` (recuadro que resalta una zona) solo existe en el estilo `demo`")
            if len(o.callout) != 4 or any(not (0.0 <= v <= 1.0) for v in o.callout) or o.callout[2] <= 0.02 or o.callout[3] <= 0.02 \
                    or o.callout[0] + o.callout[2] > 1.001 or o.callout[1] + o.callout[3] > 1.001:
                raise PlanFileError(f"Clip {k}: `callout` de {where} debe ser [x, y, ancho, alto] entre 0 y 1 y quedar dentro de la imagen")
    elif o.type == "cta":
        if not (o.title.strip() or o.text.strip()):
            raise PlanFileError(f"Clip {k}: el cierre `cta` en el segmento {o.at_segment} necesita `title` o `text`")
        if o.file:
            if library is None or o.file not in library.images:
                have = ", ".join(library.images) if library else "ninguna"
                raise PlanFileError(f"Clip {k}: la imagen `{o.file}` del cierre `cta` no está en la carpeta de materiales (hay: {have})")


def _validate_audios(k: int, c: _ClipModel, raw: list[list[int]], library) -> None:
    """Audios grabados aparte: existen, van en un punto válido y el gancho en audio empieza bien."""
    if not c.audios:
        return
    if library is None:
        raise PlanFileError(f"Clip {k}: usa `audios` pero no se indicó la carpeta de materiales (`--material`)")
    starts = {r[0] for r in raw}
    hooks = [a for a in c.audios if a.at_segment is None]
    if len(hooks) > 1:
        raise PlanFileError(f"Clip {k}: solo un audio puede abrir el video (`at_segment: null`)")
    if hooks and c.hook_clip is not None:
        raise PlanFileError(f"Clip {k}: el gancho es un audio aparte; quita `hook_clip` (no se usan los dos)")
    seen_points = set()
    for a in c.audios:
        clip = library.audios.get(a.file)
        if clip is None:
            have = ", ".join(library.audios) or "ninguno"
            raise PlanFileError(f"Clip {k}: el audio `{a.file}` no está en la carpeta de materiales (hay: {have})")
        if a.card.image and a.card.image not in library.images:
            have = ", ".join(library.images) or "ninguna"
            raise PlanFileError(f"Clip {k}: la imagen `{a.card.image}` no está en la carpeta de materiales (hay: {have})")
        if a.at_segment is not None and a.at_segment not in starts:
            raise PlanFileError(f"Clip {k}: el audio `{a.file}` va antes del segmento {a.at_segment}, pero ningún tramo de "
                                f"`ranges` empieza ahí (empiezan en: {sorted(starts)})")
        if a.at_segment in seen_points:
            raise PlanFileError(f"Clip {k}: hay dos audios en el mismo punto (segmento {a.at_segment})")
        seen_points.add(a.at_segment)
        _validate_scenes(k, a, clip)
        if a.at_segment is not None and not (a.card.text.strip() or a.card.image or a.card.scenes):
            raise PlanFileError(f"Clip {k}: el audio `{a.file}` necesita `card.text` o `card.image` (o `card.scenes`): no sale la cara mientras suena")
        if a.at_segment is None:
            if not (1.0 <= clip.duration <= 6.0):
                raise PlanFileError(f"Clip {k}: el audio de gancho `{a.file}` dura {clip.duration:.1f} s; debe durar entre 1 y 6 s "
                                    "(grábalo más corto)")
            _check_hook_words(k, f"el audio de gancho `{a.file}`", clip.words, hook=True)


def _validate_voice_only(k: int, c: _ClipModel, raw: list[list[int]]) -> None:
    where = f"Clip {k}: con `voice_only`"
    if c.hook_clip or c.overlays or c.zooms or c.style == "demo":
        raise PlanFileError(f"{where} no sale la cara: quita `hook_clip`, `overlays`, `zooms` y el estilo `demo` (las animaciones van en `card.scenes`)")
    if {a.at_segment for a in c.audios} != {None, *(r[0] for r in raw)}:
        raise PlanFileError(f"{where} hace falta un audio que abra (`at_segment: null`) y uno por cada tramo de `ranges`")


def validate_clip_models(clips: list[_ClipModel], n_segments: int, segments: list[Segment] | None = None,
                         library=None) -> None:
    """Errores claros (en español) para que el agente corrija el plan y repita."""
    last_index = n_segments - 1
    for k, c in enumerate(clips, 1):
        raw = c.ranges if c.ranges else [[c.first_segment, c.last_segment]]
        for r in raw:
            if len(r) not in (2, 4):
                raise PlanFileError(f"Clip {k}: cada tramo es [primero, último] o [primero, último, quitar_al_inicio, quitar_al_final]: {r}")
        ranges = [(r[0], r[1]) for r in raw]
        for r in ranges:
            if not (0 <= r[0] <= r[1] <= last_index):
                raise PlanFileError(f"Clip {k}: rango de segmentos fuera de la transcripción (0–{last_index}): {list(r)}")
        for a, b in zip(ranges, ranges[1:]):
            if b[0] <= a[1]:
                raise PlanFileError(f"Clip {k}: los tramos deben ir en el orden original y sin solaparse: {list(a)} → {list(b)}")
        if not c.hook_overlay.text.strip():
            raise PlanFileError(f"Clip {k}: falta `hook_overlay.text`, el gancho de los primeros 2 segundos")
        _validate_audios(k, c, raw, library)
        if c.voice_only:
            _validate_voice_only(k, c, raw)
        if segments is not None:
            for r in raw:
                ds, de = (r[2], r[3]) if len(r) == 4 else (0, 0)
                if min(ds, de) < 0:
                    raise PlanFileError(f"Clip {k}: las palabras a quitar del tramo {r[:2]} no pueden ser negativas")
                first_seg, last_seg = segments[r[0]], segments[r[1]]
                if (ds or de) and (ds >= len(first_seg.words) or (r[0] == r[1] and ds + de >= len(first_seg.words))
                                   or de >= len(last_seg.words)):
                    raise PlanFileError(f"Clip {k}: quitas más palabras de las que tiene el segmento en el tramo {r}")
            ds0 = raw[0][2] if len(raw[0]) == 4 else 0
            body_words = trimmed_words(segments[raw[0][0]], ds0, 0)
            if not c.voice_only:
                _check_hook_words(k, "el cuerpo del video (primer tramo)", body_words, hook=c.hook_clip is None)
            if c.hook_clip is not None:
                hc = c.hook_clip
                if not (0 <= hc.segment <= last_index):
                    raise PlanFileError(f"Clip {k}: `hook_clip.segment` fuera de la transcripción (0–{last_index}): {hc.segment}")
                hseg = segments[hc.segment]
                if min(hc.drop_start_words, hc.drop_end_words) < 0 or (
                        (hc.drop_start_words or hc.drop_end_words)
                        and hc.drop_start_words + hc.drop_end_words >= len(hseg.words)):
                    raise PlanFileError(f"Clip {k}: `hook_clip` quita más palabras de las que tiene el segmento {hc.segment}")
                hwords = trimmed_words(hseg, hc.drop_start_words, hc.drop_end_words)
                _check_hook_words(k, f"el gancho hablado (segmento {hc.segment})", hwords, hook=True)
                a, b = trimmed_bounds(hseg, hc.drop_start_words, hc.drop_end_words)
                if not (1.0 <= b - a <= 4.0):
                    raise PlanFileError(
                        f"Clip {k}: el gancho hablado dura {b - a:.1f} s; debe durar entre 1 y 4 s (idealmente ~2). "
                        "Elige una frase más corta o quita palabras con `drop_start_words` / `drop_end_words`.")
                if hc.segment == raw[0][0] and hc.drop_start_words == ds0:
                    raise PlanFileError(
                        f"Clip {k}: el gancho hablado es el mismo inicio del cuerpo y se repetiría pegado. "
                        "Saca el gancho de otra parte de la grabación (la frase más fuerte) o no uses `hook_clip`.")
        inside = {i for a, b in ranges for i in range(a, b + 1)}
        if c.style not in VIDEO_STYLES:
            raise PlanFileError(f"Clip {k}: `style` debe ser hablado, dinamico o demo, no `{c.style}`")
        if c.captions not in ("", "karaoke", "clean"):
            raise PlanFileError(f"Clip {k}: `captions` debe ser vacío, karaoke o clean, no `{c.captions}`")
        if len(c.emphasis) > 8 or len(c.names) > 8:
            raise PlanFileError(f"Clip {k}: `emphasis` y `names` admiten como máximo 8 palabras cada uno")
        if c.zooms and c.style == "demo":
            raise PlanFileError(f"Clip {k}: los primeros planos (`zooms`) no se usan en el estilo `demo` (la cara va en un marco fijo)")
        if len(c.zooms) > 8:
            raise PlanFileError(f"Clip {k}: demasiados primeros planos ({len(c.zooms)}); usa como máximo 8")
        for z in c.zooms:
            if z.at_segment not in inside:
                raise PlanFileError(f"Clip {k}: el primer plano apunta al segmento {z.at_segment}, que no está en los tramos elegidos")
            if not (1.1 <= z.scale <= 1.35) or not (1.0 <= z.seconds <= 5.0):
                raise PlanFileError(f"Clip {k}: un primer plano debe durar 1–5 s (`seconds`) y tener `scale` entre 1.1 y 1.35")
            if segments is not None and not (0 <= z.at_word < max(1, len(segments[z.at_segment].words))):
                raise PlanFileError(f"Clip {k}: `at_word` {z.at_word} del primer plano no existe en el segmento {z.at_segment} "
                                    f"(tiene {len(segments[z.at_segment].words)} palabras)")
        if sum(o.full for o in c.overlays) > animations.MAX_FULL:
            raise PlanFileError(f"Clip {k}: máximo {animations.MAX_FULL} gráficos a pantalla completa (`full`): la cara es la protagonista")
        for o in c.overlays:
            if o.type not in OVERLAY_TYPES:
                raise PlanFileError(f"Clip {k}: tipo de gráfico desconocido `{o.type}` "
                                    f"(usa {', '.join(OVERLAY_TYPES)})")
            if o.at_segment not in inside:
                raise PlanFileError(f"Clip {k}: el gráfico `{o.type}` apunta al segmento {o.at_segment}, que no está en los tramos elegidos")
            if segments is not None and not (0 <= o.at_word < max(1, len(segments[o.at_segment].words))):
                raise PlanFileError(f"Clip {k}: `at_word` {o.at_word} del gráfico `{o.type}` no existe en el segmento {o.at_segment} "
                                    f"(tiene {len(segments[o.at_segment].words)} palabras; cuenta desde 0)")
            if len(o.items) > 4 or len(o.bars) > 4:
                raise PlanFileError(f"Clip {k}: un gráfico admite como máximo 4 elementos")
            if _is_empty(o):
                raise PlanFileError(f"Clip {k}: el gráfico `{o.type}` en el segmento {o.at_segment} no tiene contenido")
            _validate_new_overlay(k, o, library, c.style)


def validate_corrections(corrections: list[_CorrectionModel], segments: list[Segment]) -> None:
    used: set[tuple[int, int]] = set()
    for c in corrections:
        n = len(segments[c.segment].words) if 0 <= c.segment < len(segments) else 0
        if c.count < 1 or c.word < 0 or c.word + c.count > n:
            raise PlanFileError(f"Corrección fuera de la transcripción: segmento {c.segment}, palabra {c.word}, "
                                f"cantidad {c.count} (el segmento tiene {n} palabras)")
        if not c.text.strip():
            raise PlanFileError(f"La corrección del segmento {c.segment} no tiene `text`")
        spot = {(c.segment, c.word + i) for i in range(c.count)}
        if spot & used:
            raise PlanFileError(f"Hay dos correcciones sobre la misma palabra del segmento {c.segment}")
        used |= spot


class PlanFileEditorial:
    """Lee el plan que escribió el agente de Claude Code (mismo formato JSON que la salida de la API)."""

    name = "agente"

    def __init__(self, path: str | Path, library=None):
        self.path = Path(path)
        self.library = library  # materiales (audios aparte e imágenes) que el plan puede usar

    def plan(self, segments: list[Segment], duration: float) -> EditorialPlan:
        try:
            p = _PlanModel.model_validate_json(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise PlanFileError(f"No existe el plan {self.path}") from exc
        except ValidationError as exc:
            raise PlanFileError(f"El plan {self.path} no tiene el formato esperado: {exc}") from exc
        validate_clip_models(p.clips, len(segments), segments, self.library)
        validate_corrections(p.corrections, segments)
        return _to_plan(p, self.name, {})


def plan_template() -> dict:
    """Ejemplo del JSON que debe escribir el agente."""
    copy = {"title": "…", "description": "…", "hashtags": ["#…"]}
    return {
        "director": director_names()[0], "subject": "…", "central_idea": "…", "target_audience": "…", "hook": "…",
        "editorial_decision": "publish", "reasoning": "…", "corrections": [],
        "clips": [{"first_segment": 3, "last_segment": 20, "ranges": [[3, 8], [14, 20]], "audios": [], "style": "hablado",
                   "hook_clip": {"segment": 17, "drop_start_words": 0, "drop_end_words": 0},
                   "hook_overlay": {"kicker": "…", "text": "…", "highlight": "…"},
                   "overlays": [
                       {"type": "stat", "at_segment": 5, "seconds": 3, "value": "1.000", "label": "propiedades al mes"},
                       {"type": "bars", "at_segment": 15, "title": "…", "bars": [{"label": "…", "value": 50, "display": "50 %"}]},
                       {"type": "list", "at_segment": 17, "title": "…", "items": ["…", "…", "…"]},
                       {"type": "label", "at_segment": 19, "text": "…"}],
                   "hook": "…", "topic": "…", "hook_type": "afirmacion",
                   "narrative_structure": "explicacion", "reasoning": "…", "tiktok": copy, "instagram": copy}],
    }


_provider: EditorialProvider | None = None


def set_editorial(provider: EditorialProvider | None) -> None:
    """Fija el proveedor (p. ej. el plan del agente para una ejecución de la línea de comandos)."""
    global _provider
    _provider = provider


def get_editorial() -> EditorialProvider:
    global _provider
    if _provider is None:
        s = get_settings()
        _provider = ClaudeEditorial(s.claude_model, s.claude_effort) if s.editorial_provider == "claude" else HeuristicEditorial()
    return _provider
