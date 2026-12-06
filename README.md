# VideoBrain

Editor automático y sistema de aprendizaje para videos cortos de TikTok e Instagram.

Tú grabas videos espontáneos (≈5 min), los subes desde el teléfono o el computador, y VideoBrain:

1. Transcribe en español con marcas de tiempo.
2. Decide de qué trata y qué **director creativo** corresponde.
3. Elige uno o varios fragmentos de hasta 60 s con una idea completa y un buen gancho.
4. Edita: recorta silencios, formato vertical 1080×1920, encuadre del rostro, subtítulos grandes, audio normalizado.
5. Revisa la calidad técnica y visual.
6. Te lo muestra para **aprobar, editar o rechazar**, y lo programa.
7. Publica (hoy en **modo simulado**; las APIs reales llegan en la Fase 5).
8. Mide resultados a las 24 h, 72 h y 7 días y detecta qué funciona.

## Estado del proyecto

| Fase | Estado |
|---|---|
| 1. Base (estructura, base de datos, migraciones, API, pruebas) | ✅ Terminada |
| 2. Editor automático (transcripción, cortes, render, subtítulos, QC) | ✅ Funcional (falta: zoom en énfasis) |
| 3. Directores creativos (6 especialistas + ejecutivo, Claude o heurístico) | ✅ Funcional (afinar el manual de voz) |
| 4. Panel de aprobación (web adaptable a teléfono) | ✅ Funcional (versión simple) |
| 5. Integraciones reales TikTok / Instagram | ⏳ Pendiente: requiere tus apps de desarrollador |
| 6. Aprendizaje (mediciones, patrones, niveles de confianza) | ✅ Funcional con datos simulados |
| 7. Producción cloud (Render + Supabase + R2) | ⏳ Pendiente: requiere tus cuentas |

## Probarlo en 5 minutos (en tu computador o en Codex/Claude Code)

```bash
pip install -r requirements-dev.txt          # requiere también ffmpeg instalado
cp .env.example .env
PYTHONPATH=backend alembic upgrade head      # crea las tablas (SQLite local)
PYTHONPATH=backend python -m app.cli seed-demo
PYTHONPATH=backend python -m app.cli process mi_video.mp4   # procesa un archivo de punta a punta
PYTHONPATH=backend uvicorn app.main:app --reload             # panel en http://localhost:8000
PYTHONPATH=backend python -m app.cli worker                  # en otra terminal: trabajador
```

En el panel, ingresa el `API_ADMIN_TOKEN` de tu `.env`.

## Pruebas

```bash
pytest                                                     # SQLite
TEST_DATABASE_URL=postgresql+psycopg://... pytest          # PostgreSQL real
```

## Documentación

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — cómo está construido y por qué.
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — paso a paso para Supabase, R2 y Render.
- [docs/API_SETUP.md](docs/API_SETUP.md) — crear las apps de TikTok, Meta y la clave de Claude.
- [docs/DATABASE.md](docs/DATABASE.md) — tablas y migraciones.
- [docs/SECURITY.md](docs/SECURITY.md) — secretos, tokens y permisos.
- [docs/COSTS.md](docs/COSTS.md) — costos esperados y cómo medirlos.
- [docs/TESTING.md](docs/TESTING.md) — qué se prueba.
- [docs/USO.md](docs/USO.md) — guía para el día a día (sin programar).
