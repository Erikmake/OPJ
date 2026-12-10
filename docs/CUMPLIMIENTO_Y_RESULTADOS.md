# Cumplimiento y resultados

Cuatro piezas que trabajan alrededor de la publicación. Ninguna publica nada sola.

## 1. Revisor de cumplimiento (antes de publicar)
Corre cada vez que se aprueba un clip (panel, API o asistente). Revisa:

| Control | Qué hace | Severidad |
|---|---|---|
| Datos personales | RUT y rol de causa en lo que se dice, el gancho o los textos | bloqueo |
| Promesas de ganancia | «ganancia asegurada», «vas a ganar», «sin ningún riesgo»… | bloqueo |
| Dosis | mg, cápsulas, pastillas con cantidad | bloqueo |
| Acusar delitos / nombres en una crítica / groserías / teléfonos y correos | filtro de palabras | advertencia |
| Mismo clip en dos cuentas de la misma plataforma | contenido duplicado: arriesga todas las cuentas | bloqueo |
| Cuenta con suspensión o restricción sin resolver | no se programa nada en ella | bloqueo |
| Cuenta con advertencia o video bajado en los últimos 30 días | aviso al aprobar | advertencia |

- Un **bloqueo** detiene la aprobación. Para seguir igual hay que escribir un motivo (`override_reason`), que queda en
  auditoría. Las **advertencias** se muestran y quedan guardadas en el clip (`qc_report.compliance`).
- Ver qué diría sin aprobar: `GET /api/clips/{id}/compliance?account_ids=<id1>,<id2>`.
- Las reglas están en `config/compliance.yaml` (expresiones regulares). Es un filtro de palabras: no entiende
  contexto. Ante la duda avisa y la persona decide.
- Las normas de TikTok e Instagram cambian: revisa sus normas comunitarias cada trimestre y ajusta el archivo.

### Incidentes de cuentas
Las plataformas no entregan por API (verificada) sus sanciones, así que se anotan a mano:
```bash
PYTHONPATH=backend python -m app.cli incidente @nike --tipo video_bajado --detalle "remate: bajaron el video"
PYTHONPATH=backend python -m app.cli incidente @nike --tipo suspension --detalle "7 días"
PYTHONPATH=backend python -m app.cli incidente @nike --resolver
```
Tipos: `advertencia`, `video_bajado`, `restriccion`, `suspension`, `alcance_bajo`.

## 2. Consultas y ventas por video
Cada aprobación genera un **código de seguimiento** de 5 caracteres por cuenta (p. ej. `L7K2Q`). Aparece en el panel,
en la respuesta de la API y en el aviso de Telegram. Úsalo en el comentario fijado o en el CTA («escríbeme con el
código L7K2Q»); si quieres que vaya solo al final del texto, activa `tracking_code_in_caption` en
`config/publishing.yaml`.

Cuando llega alguien por WhatsApp:
```bash
PYTHONPATH=backend python -m app.cli consulta --codigo L7K2Q --nota "pregunta por Compra Ágil"
PYTHONPATH=backend python -m app.cli consulta --id <id> --estado cliente --monto 30000   # cuando paga
```
Sin código, se puede anotar con `--clip <id>`. El producto se deduce del tema del video (licitaciones → Licitación
Pro, negocios → Cerebro Colectivo, remates → Oportunidad Judicial).

## 3. Reporte semanal de mezcla
```bash
PYTHONPATH=backend python -m app.cli reporte --dias 7
```
Muestra por tema: meta (línea editorial), porcentaje real publicado, diferencia, vistas medianas, consultas y
clientes; además, publicaciones por cuenta, clips repetidos e incidentes. Avisa cuando un tema se aleja 10 puntos o
más de su meta. API: `GET /api/report/mix?days=7`. Las metas están en `topics` de `config/directors.yaml` y una
prueba verifica que coincidan con la tabla de `instructions/linea_editorial.md`.

## 4. Fichas del guionista ↔ clips
1. El guionista escribe `trabajo/guiones/AAAA-MM-DD.json` y lo carga: `fichas cargar <archivo>`.
2. Al editar, el plan lleva `"card": "G-20261210-07"` en el clip (o después: `fichas vincular <clip> <código>`).
3. `fichas rendimiento` muestra por ficha y por historia: publicaciones, vistas, consultas y clientes.
4. El analista (`learn`) agrega dos características: **tema** e **historia**. El guionista lee el reporte, el
   rendimiento y los patrones antes de la próxima tanda.
