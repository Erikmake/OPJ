"""Personaje, línea editorial, banco de historias, director de remates y guionista."""
from __future__ import annotations

from pathlib import Path

from app.services import editorial
from app.services.transcription import Segment

ROOT = Path(__file__).resolve().parents[2]


def test_bundle_incluye_linea_editorial_e_historias():
    b = editorial.prompt_bundle()
    assert "Nike" in b["linea_editorial"] and "30 %" in b["linea_editorial"]
    assert "Banco de historias" in b["historias"]
    assert "remates" in b and "remanente" in b["remates"]


def test_system_prompt_no_trata_manuales_como_especialistas():
    p = editorial.system_prompt()
    assert "# Línea editorial" in p and "# Banco de historias" in p
    assert "Especialista `historias`" not in p and "Especialista `linea_editorial`" not in p
    assert "Especialista `remates`" in p
    assert "remates" in editorial.director_names()


def test_heuristico_clasifica_remates():
    textos = ["En un remate judicial el remanente es del dueño que perdió la propiedad.",
              "Antes de ir al remate revisa el aviso y la hipoteca en el juzgado.",
              "El martillero adjudica al mejor postor y pagas con vale vista."]
    segs = [Segment(i * 5.0, i * 5.0 + 5, t) for i, t in enumerate(textos * 2)]
    assert editorial.HeuristicEditorial().plan(segs, 30.0).director == "remates"


def test_temas_de_la_linea_editorial_suman_100():
    import re
    texto = (ROOT / "instructions/linea_editorial.md").read_text(encoding="utf-8")
    tabla = texto.split("## Temas y porcentajes")[1].split("##")[0]
    assert sum(int(x) for x in re.findall(r"\|\s*(\d+) %\s*\|", tabla)) == 100


def test_guionista_existe_y_lee_el_banco():
    skill = (ROOT / ".claude/skills/guionista/SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: guionista")
    assert "historias.md" in skill and "trabajo/guiones/" in skill
    reglas = (ROOT / "instructions/guionista.md").read_text(encoding="utf-8")
    assert "12 palabras" in reglas and "Nada inventado" in reglas


def test_conversar_existe_y_no_da_guiones():
    skill = (ROOT / ".claude/skills/conversar/SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: conversar")
    assert "conversacion.md" in skill and "trabajo/conversaciones/" in skill
    reglas = (ROOT / "instructions/conversacion.md").read_text(encoding="utf-8")
    assert "Una pregunta a la vez" in reglas and "Nada de guiones" in reglas and "Nada inventado" in reglas


def test_linea_editorial_marca_primero_y_etapas():
    texto = (ROOT / "instructions/linea_editorial.md").read_text(encoding="utf-8")
    assert "primero la marca" in texto and "Etapas" in texto
