# Base de datos

PostgreSQL en Supabase. El esquema se define en `backend/app/database/models.py` y se aplica con Alembic
(`database/migrations/`). `database/schema.sql` es una copia de referencia generada con
`alembic upgrade head --sql`; no se ejecuta a mano.

## Tablas
| Tabla | Para qué |
|---|---|
| accounts / oauth_credentials | Cuentas de destino y tokens **cifrados** (Fernet) |
| recordings | Originales subidos, duración, estado, fecha de retención |
| transcripts | Texto completo + segmentos y palabras con tiempos (JSONB) |
| creative_briefs | Decisión del director: tema, idea, público, gancho, razonamiento, versión del prompt |
| clips | Fragmentos: tiempos, texto dicho, gancho, director, estructura, reporte de QC (con la revisión de cumplimiento), ficha del guionista, estado |
| scripts | Título/descripción/hashtags por plataforma, **versionados** (las ediciones humanas crean versión nueva) |
| publishing_jobs | Programación, aprobación, reintentos, clave de idempotencia única, código de seguimiento (consultas por WhatsApp) |
| publications | Publicaciones realizadas (o simuladas) |
| metric_snapshots | Una fila por medición (24h/72h/7d/manual). Campos no entregados = NULL |
| leads | Consultas y ventas que llegaron por un video (código de seguimiento o clip), estado y monto |
| script_cards | Fichas del guionista (gancho, puntos, tema, historia) para medir qué temas e historias rinden |
| account_incidents | Avisos de la plataforma anotados a mano (advertencia, video bajado, restricción, suspensión) |
| creative_rules | Patrones detectados con evidencia, muestra y nivel de confianza |
| content_experiments | Experimentos A/B registrados manualmente |
| prompt_versions | Versiones de las instrucciones de cada director |
| processing_runs | Cada etapa del procesamiento con tiempos y errores |
| cost_events | Costo estimado por etapa |
| jobs | Cola de trabajos |
| audit_events | Registro de acciones (sin tokens) |

## Migraciones
```bash
# después de cambiar models.py
PYTHONPATH=backend alembic revision --autogenerate -m "descripción"
PYTHONPATH=backend alembic upgrade head
PYTHONPATH=backend alembic downgrade -1     # comprobar que es reversible
```

## Respaldos
El plan gratuito de Supabase no incluye respaldos diarios descargables. Antes de producción: Supabase Pro, o
un respaldo programado con `pg_dump` hacia R2.
