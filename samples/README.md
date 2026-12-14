# Muestras

Recibos sintéticos en PDF, sin datos reales. Sirven para probar el modo `llm`:

| Archivo | Qué debería pasar |
|---|---|
| `recibo_valido.pdf` | `ok` |
| `total_incorrecto.pdf` | `revisar` con `TOTAL_NO_CUADRA` |
| `sin_fecha.pdf` | `revisar` con `CAMPO_FALTANTE` en `fecha` |
| `fecha_ambigua.pdf` | `revisar` con `FECHA_AMBIGUA` (`03/04/2026`) |
| `total_ilegible.pdf` | `revisar` con `CAMPO_FALTANTE` en `total` |
| `no_es_recibo.pdf` | 422 `documento_no_reconocido` |

Con `EXTRACTOR=fake` todas dan lo mismo, porque el extractor falso ignora el documento.
`scripts/prueba_real_con_claude_code.py` las corre con un modelo real y compara con esta tabla.
