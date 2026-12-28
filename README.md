# VideoBrain

Editor automático y sistema de aprendizaje para videos cortos de TikTok e Instagram.

Tú grabas videos espontáneos (≈5 min), los subes desde el teléfono o el computador, y VideoBrain:

1. Transcribe en español con marcas de tiempo.
2. Decide de qué trata y qué **director creativo** corresponde.
3. Elige uno o varios fragmentos de hasta 60 s con una idea completa y un buen gancho.
4. Edita: recorta silencios, formato vertical 1080×1920, encuadre del rostro, estabilización si la cámara tiembla, subtítulos grandes, audio normalizado.
5. Revisa la calidad técnica y visual.
6. Te lo muestra para **aprobar, editar o rechazar**, y lo programa.
7. Publica en **modo asistido**: a la hora programada te avisa con el video y el texto listos; tú lo subes desde
   la app oficial y confirmas con un botón. (La publicación automática por API llega en la Fase 5.)
8. Mide resultados a las 24 h, 72 h y 7 días y detecta qué funciona.

## Estado del proyecto

| Fase | Estado |
|---|---|
| 1. Base (estructura, base de datos, migraciones, API, pruebas) | ✅ Terminada |
| 2. Editor automático (transcripción, cortes, render, subtítulos, QC) | ✅ Funcional (falta: zoom en énfasis) |
| 3. Directores creativos (6 especialistas + ejecutivo, Claude o heurístico) | ✅ Funcional (afinar el manual de voz) |
| 4. Panel de aprobación (web adaptable a teléfono) | ✅ Funcional (versión simple) |
| 5a. Modo asistido (publicación manual guiada + aviso por Telegram + métricas manuales) | ✅ Funcional |
| 5b. Integraciones por API TikTok / Instagram | ⏳ Pendiente: requiere tus apps de desarrollador |
| 6. Aprendizaje (mediciones, patrones, niveles de confianza) | ✅ Funcional con datos simulados |
| 7. Producción cloud (Render + Supabase + R2) | ⏳ Pendiente: requiere tus cuentas |

## Editar un video desde el chat (sin API)

Abre un chat de Claude Code en este repositorio, adjunta el video y escribe **/editar-video**. Te entrega los clips
verticales con subtítulos y los textos para TikTok e Instagram, usando tu plan de Claude. Ver
[docs/EDITAR_DESDE_EL_CHAT.md](docs/EDITAR_DESDE_EL_CHAT.md).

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
- [docs/MODO_ASISTIDO.md](docs/MODO_ASISTIDO.md) — publicar sin API y avisos por Telegram.
- [docs/EDITAR_DESDE_EL_CHAT.md](docs/EDITAR_DESDE_EL_CHAT.md) — editar videos desde el chat de Claude Code (sin API) y medir consumo.
