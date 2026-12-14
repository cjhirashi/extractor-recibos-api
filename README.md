# Extractor de recibos

Servicio que recibe un recibo o factura (PDF o imagen, como archivo o URL), extrae sus datos con un
modelo de IA con visión y los **valida con código** antes de darlos por buenos. Devuelve un estado:
`ok`, `revisar` o `error`.

```json
{"estado": "revisar",
 "recibo": {"proveedor": "Papelería López", "folio": "A-123", "fecha": "2026-12-09",
            "moneda": "MXN", "subtotal": "1000.00", "impuestos": "160.00", "total": "1200.00",
            "conceptos": [{"descripcion": "Resma de papel", "cantidad": "2", "precio_unitario": "250.00", "importe": "500.00"}]},
 "hallazgos": [{"codigo": "TOTAL_NO_CUADRA", "nivel": "critico", "campo": "total",
                "mensaje": "Se esperaba un total de 1160.00 y el recibo dice 1200.00."}]}
```

## Cómo lo pensé

Leer un recibo con un modelo es la parte fácil. Lo difícil es saber cuándo se equivocó, porque un
modelo entrega un dato mal leído con la misma seguridad que uno correcto, y en facturación un total
mal capturado que nadie revisa cuesta más que un documento que pide revisión. Por eso:

- **La IA propone, el código decide.** El modelo solo transcribe lo que ve. No suma ni corrige.
- **El estado lo fija `app/validation.py`**, con reglas que no llaman a ningún modelo.
- **Ante la duda, `revisar`.** Cualquier hallazgo, incluso un aviso, impide el `ok`.
- **El dinero va en `Decimal`**, con tolerancia de un centavo, y sale en JSON como texto
  (`"1160.00"`) para que ningún cliente lo convierta a `float` y pierda centavos.
- **Un solo paso para leer.** Se manda el PDF o la imagen directo a un modelo con visión: no hay
  OCR aparte que mantener. Es lo más simple que cumple el enunciado; el costo es que no hay una
  segunda lectura independiente (ver "Qué no se alcanzó").

## Cómo correrlo

Requiere Python 3.11 o posterior.

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
cp .env.example .env          # EXTRACTOR=fake: sin llave y sin red
uvicorn app.main:create_app --factory
curl -X POST localhost:8000/extract -F "file=@samples/recibo_valido.pdf"
```

Con `EXTRACTOR=fake` el servicio **no lee el documento**: siempre devuelve el mismo recibo, para
ver el flujo completo sin gastar. Para extraer de verdad, pon en `.env` `EXTRACTOR=llm` y
`ANTHROPIC_API_KEY`. Documentación interactiva en `http://localhost:8000/docs`.

## API

| Ruta | Qué hace |
|---|---|
| `POST /extract` | Un campo `file` (multipart) o `url` (formulario). Devuelve la extracción |
| `GET /extractions` | Lista, de la más reciente a la más antigua. Filtros `estado`, `limit` (1 a 100), `offset` |
| `GET /extractions/{id}` | Una extracción |
| `GET /health` | Que el proceso responde |

| Situación | Respuesta |
|---|---|
| Datos completos y consistentes | 201, `estado: ok` |
| Incompleto o inconsistente (total distinto de la suma, falta un campo, fecha rara) | 201, `estado: revisar` y la lista de `hallazgos` |
| El documento no es un recibo | 422 `documento_no_reconocido`; queda guardado como `error` |
| El proveedor falla o no responde a tiempo | 502 `proveedor_error` o 504 `proveedor_timeout`; guardado como `error` |
| El modelo no devuelve los datos con el formato pedido | 502 `salida_invalida`; guardado como `error` |
| Tipo no admitido, archivo grande, URL interna, parámetros inválidos | 415, 413, 422; no se guarda |

Todo error tiene la forma `{"error": {"codigo", "mensaje", "extraccion_id"?}}`.

## Reglas de validación

`CAMPO_FALTANTE` (proveedor, folio, fecha, total, conceptos), `FECHA_INVALIDA` y `FECHA_FUTURA`,
`IMPORTE_INVALIDO`, `CONCEPTO_INCOMPLETO`, `CONCEPTO_NO_CUADRA` (cantidad por precio),
`SUMA_NO_CUADRA` (conceptos contra subtotal), `TOTAL_NO_CUADRA` (subtotal más impuestos contra
total; sin subtotal, la suma de conceptos), `TOTAL_NO_POSITIVO`, `MONEDA_FALTANTE` y
`MONEDA_INVALIDA`. Están en [app/validation.py](app/validation.py), cada una con su prueba.

## Qué hace el servicio y qué no

Lo que hay: extracción con visión, validación aritmética y de campos, persistencia en SQLite,
descarga por URL con protección SSRF (solo http y https, puertos 80 y 443, direcciones públicas,
redirecciones revalidadas), plazo y reintentos del proveedor configurables, 78 pruebas que no
llaman a la red.

## Qué no se alcanzó y por qué

- **No se ha probado contra el proveedor real.** Las pruebas usan un transporte HTTP simulado que
  comprueba la forma de la petición, pero no sé aún si el modelo configurado acepta esos
  parámetros ni qué tan bien lee recibos reales. Falta la prueba de humo con una llave real.
- **No hay cifras de exactitud ni de costo.** No tengo recibos reales etiquetados; las muestras de
  `samples/` son sintéticas.
- **No verifico que el valor extraído aparezca en el documento.** Un modelo puede devolver un total
  coherente con los conceptos y aun así inventado. La validación solo ve aritmética y campos.
- **Sin autenticación.** Es condición de despliegue, no una opción.
- **La extracción es síncrona.** Una petición espera al proveedor. Sin cola ni trabajadores.
- **No se deduplica.** El mismo archivo enviado dos veces se paga dos veces.
- **No se guarda el documento original**, solo su `sha256` y el nombre.
- **La descarga por URL no fija la IP resuelta**, así que un DNS malicioso podría cambiarla entre la
  validación y la conexión (DNS rebinding).

Lo que falta para producción está en [DEFINICION_DE_DONE.md](DEFINICION_DE_DONE.md).

## Pruebas

```bash
./check.sh     # ruff format, ruff check y pytest
```

Ninguna prueba llama al proveedor ni a internet: el extractor real se prueba con `httpx` simulado y
la descarga con transporte y DNS simulados.

## Estructura

| Archivo | Qué es |
|---|---|
| `app/main.py` | Rutas |
| `app/service.py` | Caso de uso: documento a extracción guardada |
| `app/extractor.py` | Llamada al modelo (y un extractor falso para demostración) |
| `app/validation.py` | Reglas que deciden el estado |
| `app/models.py` | Recibo y lectura tolerante de importes |
| `app/storage.py` | SQLite |
| `app/fetcher.py` | Descarga por URL |
| `app/errors.py`, `app/config.py` | Errores con su HTTP y configuración |
| `CLAUDE.md` | Cómo dirijo a la IA con la que se construyó |
| `samples/` | Recibos sintéticos de ejemplo |

## Autor

Carlos Jiménez Hirashi.
