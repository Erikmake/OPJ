# Instrucciones para agentes de desarrollo (Codex, Claude Code)

## Qué es
VideoBrain: editor automático de videos cortos + publicación + aprendizaje. Ver README.md y docs/ARCHITECTURE.md.

## Reglas
- **Persistencia:** el entorno del agente es temporal. Nunca guardes datos de producción en el repo ni en el
  computador virtual. Datos → PostgreSQL (Supabase). Videos → R2. Código → GitHub.
- **Secretos:** nunca subas `.env`, tokens ni claves. Solo `.env.example` con valores vacíos.
- **Publicación:** jamás publiques contenido real sin aprobación expresa del usuario. Las pruebas siempre usan
  `PUBLISHING_MODE=simulated`.
- **APIs externas:** antes de implementar TikTok o Instagram, revisa su documentación oficial vigente. No inventes
  endpoints, permisos, campos ni límites. Solo APIs oficiales; nunca automatización de navegador con contraseñas.
- **Migraciones:** todo cambio de modelo (`backend/app/database/models.py`) va con una migración Alembic nueva
  (`alembic revision --autogenerate`), probada con upgrade y downgrade. No edites migraciones ya aplicadas.
- **Fases:** no declares una fase terminada hasta que sus pruebas pasen (`pytest`).
- No sobrescribas scripts funcionales sin revisarlos. No dupliques responsabilidades.
- **Edición desde el chat:** si el usuario sube un video o pide editar uno, sigue
  `.claude/skills/editar-video/SKILL.md`: tú escribes el plan editorial (no uses la API de Claude ni pidas claves).
  Esto es uso interactivo del plan del usuario; lo prohibido es sacar credenciales de la sesión para automatizar.
- **Capturas:** solo de páginas públicas con `python -m app.cli capture`, sin iniciar sesión ni usar contraseñas; si un sitio no abre
  no se busca un rodeo (se pide permitir el host o la captura al usuario). Nunca se inventan capturas ni datos.
- **Gancho:** todo video abre con un gancho de ~2 s (`hook_clip` + `hook_overlay`): una afirmación completa que se
  entiende sola, nunca con conectores («ya que», «entonces»), saludos ni dudas. Reglas en
  `instructions/manual_ganchos_y_graficos.md`; el programa las valida (`validate_clip_models`).

## Comandos
```bash
pip install -r requirements-dev.txt
pytest                                   # todas las pruebas (SQLite)
TEST_DATABASE_URL=postgresql+psycopg://vb:vb@localhost/videobrain_test pytest
PYTHONPATH=backend alembic upgrade head
PYTHONPATH=backend python -m app.cli --help
PYTHONPATH=backend uvicorn app.main:app --reload
```

## Mapa del código
- `backend/app/api/` rutas HTTP (sin lógica pesada).
- `backend/app/services/` lógica: `pipeline.py` orquesta; `editorial.py` directores; `video_editor.py` FFmpeg;
  `publishing.py` aprobación e idempotencia; `learning.py` análisis; `queue.py` cola sobre PostgreSQL;
  `compliance.py` revisor de cumplimiento al aprobar (reglas en `config/compliance.yaml`, un clip por plataforma,
  incidentes de cuentas); `business.py` consultas/ventas por video, fichas del guionista y reporte de mezcla de temas
  (`topics` en `config/directors.yaml`). Comandos: `reporte`, `consulta`, `fichas`, `incidente`.
- `backend/app/services/voice_activity.py` pausas y límites reales de cada palabra (corrige a Whisper); `glossary.py` +
  `config/glosario.yaml` vocabulario y errores de transcripción; `process --borrador` da una vista previa rápida.
- `backend/app/services/voice_clone.py` + comando `voz`: voz clonada de la propia persona (Qwen3-TTS en `models/voz-env`, opcional). Solo con su
  autorización y texto aprobado; el archivo queda marcado y `compliance.py` avisa que hay que etiquetar el clip como IA.
- `backend/app/services/dubbing.py` + comando `doblar`: el mismo video, con la cara de la persona y su voz clonada; la imagen se ajusta a la voz.
  Sale una grabación nueva (`doblado.mp4` + `transcripcion.json`) que se edita con `process`. Queda marcada como voz de IA.
- `backend/app/integrations/` plataformas (simulada, TikTok, Instagram).
- `backend/app/services/styles.py` estilos de video que elige el director (`hablado`, `dinamico`, `demo`); `scripts/capture.mjs`
  (comando `capture`) saca capturas de páginas públicas como material del estilo `demo`.
- `backend/app/services/animations.py` animaciones (`flow`, `timeline`, `ring`, `icon`, `map`, `full`, `card.scenes`; `voice_only` = video narrado sin cara), sus reglas y el detector de
  «Oportunidades de animación» del encargo; se dibujan en `remotion/src/Graphics.tsx`. Cuándo usarlas: sección 3c del manual. Ciudades en
  `config/mapa.yaml`. Skill `.claude/skills/animar/`.
- `.claude/skills/editar-video/` edición desde el chat (docs/EDITAR_DESDE_EL_CHAT.md).
- `instructions/` prompts de los directores (versionados automáticamente en `prompt_versions`).
- `instructions/linea_editorial.md` (personaje de Nike, temas y porcentajes) e `instructions/historias.md` (banco de
  historias que alimenta la persona): los leen los directores y el guionista.
- `.claude/skills/guionista/` + `instructions/guionista.md`: fichas para la próxima grabación (antes de grabar); los
  directores editan después. Las fichas se guardan en `trabajo/guiones/` (no se suben) y se cargan a la base con
  `fichas cargar`; el plan editorial las une al clip con `card`, y el analista mide qué temas e historias rinden.
- `.claude/skills/conversar/` + `instructions/conversacion.md`: conversación previa a grabar (compañero que pregunta y
  repregunta; sin guiones para memorizar). Saca ganchos, tarjetas para hablar e historias nuevas; guarda en
  `trabajo/conversaciones/` y carga con `fichas cargar`.
- `instructions/preferencias.md` correcciones de la persona a videos anteriores; mandan sobre los demás manuales.
- `config/*.yaml` parámetros sin secretos.
- `Dockerfile` (API, liviano) y `Dockerfile.worker` (edición: Whisper, RNNoise, Node/Remotion). El trabajador tiene 2 GB: la voz
  se procesa aparte de la imagen en `render_clip` para no agotarlos.

## Al terminar cada fase, informa
Archivos creados · funcionalidades · pruebas ejecutadas y resultados · errores pendientes · costos estimados ·
cómo continuar.
