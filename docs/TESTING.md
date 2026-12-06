# Pruebas

```bash
pytest                                                        # SQLite temporal
TEST_DATABASE_URL=postgresql+psycopg://vb:vb@localhost/videobrain_test pytest   # PostgreSQL
```

| Archivo | Cubre |
|---|---|
| test_end_to_end.py | Condiciones de entrega: carga múltiple (incluye archivo dañado), procesamiento, video 1080×1920 H.264/AAC, recorte de silencios, URL firmada, edición de textos, aprobación a 2 cuentas, TikTok privado, publicación simulada **sin duplicados**, métricas 24h/72h/7d sin inventar campos, análisis, costos, recuperación tras reconstruir el entorno |
| test_media_and_retention.py | Archivo dañado, transcripción con palabras, render desde original vertical, QC que detecta formato incorrecto, retención (borra vencidos, conserva pendientes), doble ejecución de publicación, reintentos y fallo definitivo |
| test_units.py | Validación de cortes (máximo 60 s, solapes, mínimos, varios clips), mapeo de tiempos y subtítulos, cola (deduplicación, reintentos), cifrado, niveles de confianza, director heurístico, calendario |
| test_assisted.py | Modo asistido: pasa a «listo» sin publicar, texto armado, confirmación sin duplicados, métricas manuales sin sobrescribir, sin métricas por API en modo real, posponer, aviso por Telegram (video + texto) y fallo del aviso sin filtrar el token |
| test_editorial_claude.py | Proveedor Claude con cliente simulado: salida estructurada, director desconocido, rechazo |

Ninguna prueba publica contenido real ni llama APIs pagadas.
