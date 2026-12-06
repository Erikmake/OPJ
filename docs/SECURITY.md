# Seguridad

- **Secretos** solo como variables de entorno en Render (y en tu `.env` local, que está en `.gitignore`).
- **Tokens OAuth** cifrados con Fernet (`TOKEN_ENCRYPTION_KEY`) antes de guardarse. Si se pierde la clave, hay que
  reconectar las cuentas; si se filtra, rotarla y reconectar.
- **Panel/API** protegidos con `API_ADMIN_TOKEN` (cabecera `Authorization: Bearer …`). Usa un valor largo y aleatorio.
- **Videos**: solo URLs firmadas con vencimiento (R2 o firma HMAC local). El bucket R2 debe ser privado.
- **Supabase**: la API usa la cadena de conexión del servidor; nunca expongas la `service_role` key en el navegador.
  Activa RLS en las tablas si algún día se accede desde el frontend directamente.
- **Registros**: `audit_events` guarda aprobaciones, publicaciones y borrados; las claves con "token", "secret" o
  "password" se ocultan automáticamente.
- **Publicación**: modo simulado por defecto; publicación automática desactivada por cuenta salvo habilitación explícita.
- **Prohibido**: automatización de navegador con contraseñas de redes sociales, o usar credenciales de sesión de
  Codex/Claude Code como API de producción. Sí está permitido editar desde un chat de Claude Code, donde el usuario
  pide la edición y el agente escribe el plan (`docs/EDITAR_DESDE_EL_CHAT.md`).
