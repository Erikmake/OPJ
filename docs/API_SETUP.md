# Cuentas de desarrollador y claves

> Antes de implementar cada integración (Fase 5), el agente debe revisar la documentación oficial vigente.

## Claude
Las decisiones editoriales automáticas usan la API de Anthropic, que se paga por uso y es **distinta** de una
suscripción a Claude o Codex.
1. Crea una cuenta en https://console.anthropic.com → **Billing** (carga un saldo pequeño para empezar).
2. **API Keys → Create Key**. Cópiala en la variable `ANTHROPIC_API_KEY` de Render.
3. `EDITORIAL_PROVIDER=claude`. Modelo por defecto `claude-opus-5-5` con esfuerzo `medium`
   (`CLAUDE_MODEL`, `CLAUDE_EFFORT`). Puedes cambiar a `claude-sonnet-5-5` si quieres reducir costo; mide la calidad antes.

## TikTok
1. https://developers.tiktok.com → *Manage apps* → **Connect an app**.
2. Agrega los productos **Login Kit**, **Content Posting API** (activa *Direct Post*) y **Display API** (para `video.list`).
3. Scopes: `user.info.basic`, `video.publish`, `video.list`.
4. Redirect URI: `https://TU-API.onrender.com/api/oauth/tiktok/callback` (se implementa en la Fase 5).
5. Si se publica con `PULL_FROM_URL`, TikTok exige verificar el dominio de las URLs de video (dominio propio en R2).
6. **Importante:** hasta aprobar la auditoría de TikTok, todo lo publicado por API queda **privado**. Prepara la
   solicitud de auditoría con capturas del panel y del flujo de aprobación humana.
7. Variables: `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`.

## Instagram (Meta)
1. Tu cuenta de Instagram debe ser **profesional** (creador o empresa).
2. https://developers.facebook.com/apps → *Create app* → caso de uso de **Instagram API** con *Instagram Login*.
3. Permisos de publicación de contenido e insights según la documentación vigente; para usarlos con cuentas que no
   sean de prueba se requiere **App Review**.
4. Redirect URI: `https://TU-API.onrender.com/api/oauth/instagram/callback` (Fase 5).
5. Variables: `META_APP_ID`, `META_APP_SECRET`.
6. Instagram descarga el video desde una URL pública temporal: el sistema entrega una URL firmada de R2 válida por horas.
