# Muestras

Recibos sintéticos en PDF, sin datos reales. Sirven para probar el modo `llm`:

| Archivo | Qué debería pasar |
|---|---|
| `recibo_valido.pdf` | `ok` |
| `total_incorrecto.pdf` | `revisar` con `TOTAL_NO_CUADRA` |
| `sin_fecha.pdf` | `revisar` con `CAMPO_FALTANTE` en `fecha` |
| `fecha_ambigua.pdf` | `revisar`: la fecha no sale en formato AAAA-MM-DD sin ambigüedad |
| `total_ilegible.pdf` | `revisar`: el total no se lee o no cuadra |
| `no_es_recibo.pdf` | 422 `documento_no_reconocido` |

Con `EXTRACTOR=fake` todas dan lo mismo, porque el extractor falso ignora el documento.
