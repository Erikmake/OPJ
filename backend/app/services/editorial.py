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
    return bundle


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


class _ClipModel(BaseModel):
    first_segment: int
    last_segment: int
    hook: str
    topic: str
    hook_type: str
    narrative_structure: str
    reasoning: str
    tiktok: _CopyModel
    instagram: _CopyModel


class _PlanModel(BaseModel):
    director: str
    subject: str
    central_idea: str
    target_audience: str
    hook: str
    editorial_decision: str
    reasoning: str
    clips: list[_ClipModel]


def system_prompt() -> str:
    """Instrucciones completas del equipo editorial (las mismas para la API y para el agente del chat)."""
    b = prompt_bundle()
    specialists = "\n\n".join(f"## Especialista `{k}`\n{v}" for k, v in b.items()
                              if k not in ("ejecutivo", "manual_de_voz", "manual_edicion"))
    cfg = video_config()["clips"]
    return (
        "Eres el equipo editorial de VideoBrain: un director ejecutivo y sus especialistas.\n\n"
        f"# Director ejecutivo\n{b['ejecutivo']}\n\n{specialists}\n\n"
        f"# Manual de voz\n{b['manual_de_voz']}\n\n# Manual de edición\n{b['manual_edicion']}\n\n"
        "# Formato de la respuesta\n"
        f"- `director` debe ser uno de: {', '.join(director_names())}.\n"
        "- `editorial_decision`: `publish` si hay al menos un clip publicable, si no `discard` (y `clips` vacío).\n"
        "- Cada clip es un rango **inclusivo** de índices de segmentos [first_segment, last_segment] de la transcripción.\n"
        f"- Duración de cada clip: idealmente {cfg['target_min']}–{cfg['target_max']} s, nunca más de {cfg['max_duration']} s, "
        f"mínimo {cfg['min_duration']} s. Los clips no se solapan. Máximo {cfg['max_clips_per_recording']} clips.\n"
        "- `hook` debe ser una frase literal (o casi literal) del primer segmento del clip.\n"
        "- `hook_type`: pregunta | error_comun | cifra | historia | opinion | afirmacion.\n"
        "- `narrative_structure`: problema_solucion | historia | lista | opinion | explicacion.\n"
        "- Títulos, descripciones y hashtags en español, siguiendo el manual de voz; adapta el tono a cada plataforma."
    )


def format_segments(segments: list[Segment], duration: float) -> str:
    lines = [f"[{i}] ({s.start:.1f}–{s.end:.1f}s) {s.text.strip()}" for i, s in enumerate(segments)]
    return f"Duración total: {duration:.1f} s. Transcripción por segmentos:\n\n" + "\n".join(lines)


def _to_plan(p: _PlanModel, provider: str, usage: dict) -> EditorialPlan:
    clips = [
        ClipProposal(
            c.first_segment, c.last_segment, c.hook, c.topic, c.hook_type, c.narrative_structure, c.reasoning,
            {"tiktok": PlatformCopy(**c.tiktok.model_dump()), "instagram": PlatformCopy(**c.instagram.model_dump())},
        )
        for c in p.clips
    ]
    director = p.director if p.director in director_names() else "observador"
    return EditorialPlan(director, p.subject, p.central_idea, p.target_audience, p.hook,
                         p.editorial_decision, p.reasoning, clips, provider, usage)


class ClaudeEditorial:
    name = "claude"

    def __init__(self, model: str, effort: str):
        import anthropic

        self.client = anthropic.Anthropic()  # lee ANTHROPIC_API_KEY del entorno
        self.model = model
        self.effort = effort

    def plan(self, segments: list[Segment], duration: float) -> EditorialPlan:
        import anthropic

        user = format_segments(segments, duration)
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
        p: _PlanModel = response.parsed_output
        usage = {"model": response.model, "input_tokens": response.usage.input_tokens,
                 "output_tokens": response.usage.output_tokens}
        return _to_plan(p, self.name, usage)


# ----------------------------------------------------------------------------- agente (chat de Claude Code)
class PlanFileError(ValueError):
    pass


class PlanFileEditorial:
    """Lee el plan que escribió el agente de Claude Code (mismo formato JSON que la salida de la API)."""

    name = "agente"

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def plan(self, segments: list[Segment], duration: float) -> EditorialPlan:
        try:
            p = _PlanModel.model_validate_json(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise PlanFileError(f"No existe el plan {self.path}") from exc
        except ValidationError as exc:
            raise PlanFileError(f"El plan {self.path} no tiene el formato esperado: {exc}") from exc
        bad = [c for c in p.clips if not (0 <= c.first_segment <= c.last_segment < len(segments))]
        if bad:
            raise PlanFileError(f"Rangos de segmentos fuera de la transcripción (0–{len(segments) - 1}): "
                                + ", ".join(f"[{c.first_segment}, {c.last_segment}]" for c in bad))
        return _to_plan(p, self.name, {})


def plan_template() -> dict:
    """Ejemplo del JSON que debe escribir el agente."""
    copy = {"title": "…", "description": "…", "hashtags": ["#…"]}
    return {
        "director": director_names()[0], "subject": "…", "central_idea": "…", "target_audience": "…", "hook": "…",
        "editorial_decision": "publish", "reasoning": "…",
        "clips": [{"first_segment": 0, "last_segment": 5, "hook": "…", "topic": "…", "hook_type": "afirmacion",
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
