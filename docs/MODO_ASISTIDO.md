# Modo asistido (publicar sin API, de forma permitida)

Mientras TikTok e Instagram no aprueben la app de desarrollador, cada cuenta funciona en **modo asistido**:

1. Grabas y subes → el sistema edita → tú **revisas y apruebas** con fecha y hora.
2. A la hora programada el video queda **listo** en la pestaña **Publicar** del panel y, si configuraste Telegram,
   te llega al teléfono el video + el texto.
3. En el teléfono: **Preparar video → Compartir a la app** (el texto se copia solo) → eliges TikTok o Instagram →
   pegas el texto → publicas.
4. Vuelves al panel y aprietas **✅ Ya lo publiqué** (opcional: pega el enlace del video).
5. A las 24 h / 72 h / 7 d anotas las métricas que ves en la app (pestaña Publicaciones → *Anotar métricas*).
   Con ellas funciona el aprendizaje.

Todo esto usa solo las apps oficiales: no hay automatización de navegador ni contraseñas guardadas, así que no
arriesga tus cuentas.

Cuando una plataforma apruebe la API, cambia la cuenta a **API** en la pestaña Cuentas: desde ese momento se
publica sola a la hora programada (igual que siempre, solo lo aprobado).

## Avisos por Telegram (opcional, gratis)
1. En Telegram, habla con **@BotFather** → `/newbot` → elige nombre → te entrega el **token** del bot.
2. Envíale cualquier mensaje a tu bot nuevo.
3. Abre en el navegador `https://api.telegram.org/bot<TOKEN>/getUpdates` y copia el número de `"chat":{"id": …}`.
4. En Render (o tu `.env`): `NOTIFY_PROVIDER=telegram`, `TELEGRAM_BOT_TOKEN=<token>`, `TELEGRAM_CHAT_ID=<id>`.

El bot envía el video (si pesa menos de 50 MB) y un mensaje aparte con el texto listo para copiar. Desde Telegram
también puedes compartir el video directo a TikTok o Instagram.

## Detalles
- Si el aviso falla, el video igual queda en la pestaña Publicar (el error se muestra en la tarjeta).
- **Posponer 1 h** devuelve el video a la cola y vuelve a avisar a la nueva hora.
- Un doble clic en «Ya lo publiqué» no crea publicaciones duplicadas.
- Los videos listos nunca se borran por la política de retención hasta que confirmes.
