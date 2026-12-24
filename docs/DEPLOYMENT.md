# Despliegue paso a paso (para no programadores)

Orden recomendado. Guarda cada clave en un gestor de contraseñas, **nunca** en GitHub ni en el chat.

## 1. Supabase (base de datos)
1. Entra a https://supabase.com/dashboard → **New project**. Región: *South America (São Paulo)*.
2. Guarda la contraseña de la base de datos.
3. **Project Settings → Database → Connection string → Session pooler**. Cópiala y cambia el inicio
   `postgresql://` por `postgresql+psycopg://`. Ese es tu `DATABASE_URL`.
4. Las tablas las crea el sistema solo (`alembic upgrade head` se ejecuta al iniciar la API).

## 2. Cloudflare R2 (videos)
1. https://dash.cloudflare.com → **R2 Object Storage** → *Create bucket* → nombre `videobrain` (privado).
2. **Manage R2 API Tokens → Create API token** con permiso *Object Read & Write* solo para ese bucket.
3. Anota: `R2_ACCOUNT_ID` (Account ID), `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`.
4. En el bucket → **Settings → CORS policy**, permite que el panel suba archivos:
   ```json
   [{"AllowedOrigins":["https://TU-SERVICIO.onrender.com"],"AllowedMethods":["PUT","GET"],"AllowedHeaders":["*"],"MaxAgeSeconds":3600}]
   ```
5. (Opcional) **Object lifecycle rules**: borrar `originals/` a los 35 días como red de seguridad.

## 3. Clave de Claude (decisiones editoriales)
Ver [API_SETUP.md](API_SETUP.md#claude). Sin clave, usa `EDITORIAL_PROVIDER=heuristic`.

## 4. Render (API + trabajador)
1. https://dashboard.render.com → **New → Blueprint** → conecta el repositorio de GitHub.
2. Render lee `render.yaml` y crea `videobrain-api` (web, `Dockerfile`) y `videobrain-worker` (`Dockerfile.worker`: incluye
   Whisper, la limpieza de ruido y los gráficos animados; pesa ~4 GB y tarda varios minutos en construirse).
3. Completa las variables marcadas como secretas en ambos servicios:
   `DATABASE_URL`, `API_ADMIN_TOKEN`, `URL_SIGNING_SECRET`, `TOKEN_ENCRYPTION_KEY`, `PUBLIC_BASE_URL`
   (la URL `https://….onrender.com` de la API), `R2_*`, `ANTHROPIC_API_KEY`.
   - `TOKEN_ENCRYPTION_KEY`: `python -m app.cli gen-key`.
   - `API_ADMIN_TOKEN` y `URL_SIGNING_SECRET`: textos aleatorios largos (p. ej. `openssl rand -hex 32`).
     En producción el sistema no arranca con las claves de ejemplo ni con menos de 16 caracteres.
4. Abre la URL de la API: verás el panel. Ingresa tu `API_ADMIN_TOKEN`.
5. `PUBLISHING_MODE` queda en `simulated` hasta terminar la Fase 5.

## 5. Primera prueba real
Sube 5 grabaciones desde el panel → espera a que aparezcan en **Revisión** → revisa la pestaña **Costos**.
Con esos números decide si conviene un plan mayor (no contratar antes de medir).

## Reconstruir desde cero
Todo el estado vive en Supabase y R2. Un entorno nuevo solo necesita: clonar el repositorio, configurar las mismas
variables de entorno y arrancar. Nada se pierde al destruir el computador virtual de Codex/Claude Code.
