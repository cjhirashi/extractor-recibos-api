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
| `POST /extract` | Un campo `file` (multipart) o `url` (formulario). Con `?reprocesar=true` fuerza una extracción nueva |
| `GET /extractions` | Lista, de la más reciente a la más antigua. Filtros `estado`, `limit` (1 a 100), `offset` |
| `GET /extractions/{id}` | Una extracción |
| `GET /health` | Que el proceso responde |

| Situación | Respuesta |
|---|---|
| Datos completos y consistentes | 201, `estado: ok` |
| El mismo archivo ya se procesó (y no fue `error`) | 200 con la extracción existente, sin llamar al modelo |
| Incompleto o inconsistente (total distinto de la suma, falta un campo, fecha rara, folio repetido) | 201, `estado: revisar` y la lista de `hallazgos` |
| El documento no es un recibo | 422 `documento_no_reconocido`; queda guardado como `error` |
| El proveedor falla o no responde a tiempo | 502 `proveedor_error` o 504 `proveedor_timeout`; guardado como `error` |
| El modelo no devuelve los datos con el formato pedido | 502 `salida_invalida`; guardado como `error` |
| Tipo no admitido, archivo grande, URL interna, parámetros inválidos | 415, 413, 422; no se guarda |

Todo error tiene la forma `{"error": {"codigo", "mensaje", "extraccion_id"?}}`.

## Reglas de validación

`CAMPO_FALTANTE` (proveedor, folio, fecha, total, conceptos), `FECHA_AMBIGUA` (`03/04/2026` puede
ser 3 de abril o 4 de marzo: no se adivina), `FECHA_INVALIDA` y `FECHA_FUTURA`,
`IMPORTE_INVALIDO`, `CONCEPTO_INCOMPLETO`, `CONCEPTO_NO_CUADRA` (cantidad por precio),
`SUMA_NO_CUADRA` (conceptos contra subtotal), `TOTAL_NO_CUADRA` (subtotal más impuestos contra
total; sin subtotal, la suma de conceptos), `TOTAL_NO_POSITIVO` y `FOLIO_DUPLICADO`. La
moneda es opcional: muchos recibos no la imprimen y exigirla mandaría todo a revisión. Están en [app/validation.py](app/validation.py), cada una con su prueba.

## Duplicados

Hay dos defensas, porque un duplicado puede llegar de dos maneras:

- **El mismo archivo** (mismo `sha256`): se devuelve la extracción que ya existe, con 200 y sin
  llamar al modelo, que es donde está el costo. Un archivo cuya extracción terminó en `error` sí se
  vuelve a procesar, porque el fallo pudo ser pasajero.
- **La misma factura en otro archivo** (un reescaneo, una foto, un PDF regenerado): se identifica
  por **proveedor + folio**, normalizados sin acentos, mayúsculas, espacios, guiones ni ceros a la
  izquierda. El folio es único por emisor, no en general: `A-123` de dos proveedores distintos son
  facturas distintas, y dos facturas del mismo monto con folios distintos también. Como el folio solo
  se conoce después de leer el documento, hay que extraer primero; la factura se guarda como `revisar`
  con un hallazgo crítico `FOLIO_DUPLICADO` que nombra la extracción original. **No se rechaza**,
  porque un folio mal leído parecería un duplicado sin serlo: lo decide una persona.

**Envíos simultáneos.** Si el mismo archivo llega varias veces a la vez, se procesa una sola vez: un
candado por `sha256` hace que los demás esperen y reciban ese resultado con 200. Buscar el folio y
guardar van bajo otro candado corto (sin incluir la llamada al modelo), para que dos archivos
distintos con el mismo folio, enviados a la vez, también se marquen. Los candados viven en el proceso:
con varias instancias, un índice único parcial en la base (`sha256` de las extracciones que no son
`error` ni reprocesos pedidos) impide el registro doble, pero el segundo envío sí paga al modelo.

## Qué hace el servicio y qué no

Lo que hay: extracción con visión, validación aritmética y de campos, persistencia en SQLite,
descarga por URL con protección SSRF (solo http y https, puertos 80 y 443, direcciones públicas,
redirecciones revalidadas), plazo y reintentos del proveedor configurables, 122 pruebas que no
llaman a la red.

## Qué no se alcanzó y por qué

- **El modo real se probó con pocas muestras.** Ver "Prueba con un modelo real": 6 documentos
  sintéticos de una página, que no sustituyen a recibos reales etiquetados ni miden exactitud. No
  uso `strict` en la herramienta: no pude confirmar cómo trata los campos opcionales y los tipos
  nulos, y un esquema rechazado haría fallar todas las llamadas. La validación del código ya cubre
  una salida mal formada.
- **No hay cifras de exactitud.** No tengo recibos reales etiquetados; las muestras de `samples/`
  son sintéticas. El costo solo se midió en esas muestras.
- **No verifico que el valor extraído aparezca en el documento.** Un modelo puede devolver un total
  coherente con los conceptos y aun así inventado. La validación solo ve aritmética y campos.
- **Sin autenticación.** Es condición de despliegue, no una opción.
- **La extracción es síncrona.** Una petición espera al proveedor. Sin cola ni trabajadores.
- **Los duplicados tienen límites.** Con varias instancias, el segundo envío simultáneo del mismo
  archivo paga al modelo aunque no genere un registro doble (el candado es del proceso). Dos facturas
  iguales con distinto archivo, enviadas a la vez a instancias distintas, no se marcan entre sí. Un
  duplicado cuyo folio el modelo lea mal no se detecta. Y `reprocesar=true` sobre una factura ya
  extraída queda marcada como duplicada de sí misma.
- **No se guarda el documento original**, solo su `sha256` y el nombre.
- **La descarga por URL no fija la IP resuelta**, así que un DNS malicioso podría cambiarla entre la
  validación y la conexión (DNS rebinding).

Lo que falta para producción está en [DEFINICION_DE_DONE.md](DEFINICION_DE_DONE.md).

## Cómo evolucionaría: pasar a asíncrono

Hoy `POST /extract` espera al modelo y responde con el resultado. Lo dejé así porque el enunciado
pide que ese endpoint devuelva el JSON, y una cola es una pieza más que operar y probar. Con el
volumen de un uso real (decenas de miles de documentos al mes) lo siguiente sería hacerlo asíncrono:

1. `POST /extract` guarda el documento y responde 202 con un `id`.
2. Aparece el estado `procesando`; el cliente consulta `GET /extractions/{id}` o recibe un webhook.
3. Trabajadores aparte toman los trabajos de una cola, con reintentos y apagado ordenado.
4. La deduplicación ocurre al encolar, y el candado por archivo deja de hacer falta.

La opción más simple es una tabla de trabajos en PostgreSQL con `FOR UPDATE SKIP LOCKED`, sin
infraestructura nueva; Redis o una cola gestionada vendrían cuando el volumen lo pida. Cambia el
contrato de la API (el cuarto estado y la respuesta 202), así que se haría como una versión nueva
de la ruta y no como un cambio silencioso. No lo medí ni lo construí: es una dirección, no un
resultado.

## Prueba con un modelo real

`python scripts/prueba_real.py --con api` pasa las 6 muestras por el mismo `Procesador` que usa la
API, con la ruta real del servicio: el SDK de Anthropic, el PDF en base64 y la herramienta
`registrar_recibo`, con el modelo por omisión (`claude-sonnet-5-5`). Resultado del 2026-12-14, 6 de
6 con el estado esperado:

```text
OK  recibo_valido.pdf      esperado=ok       obtenido=ok       []
OK  total_incorrecto.pdf   esperado=revisar  obtenido=revisar  ['TOTAL_NO_CUADRA']
OK  sin_fecha.pdf          esperado=revisar  obtenido=revisar  ['CAMPO_FALTANTE']
OK  fecha_ambigua.pdf      esperado=revisar  obtenido=revisar  ['FECHA_AMBIGUA']
OK  total_ilegible.pdf     esperado=revisar  obtenido=revisar  ['CAMPO_FALTANTE']
OK  no_es_recibo.pdf       esperado=error    obtenido=error    ['documento_no_reconocido']
```

Cada documento de una página usó unos 2,600 tokens de entrada y unos 340 de salida, del orden de
un centavo de dólar a precio de lista. Es una medida de documentos sintéticos y cortos, no una
estimación para recibos reales. Esa prueba la hice con una llave temporal, de un solo uso; con
`--con claude-code` se repite sin llave, usando `claude -p`, y solo prueba la lectura del modelo y la
validación.

**Lo que mostraron las pruebas reales, y no las simuladas:**
- La primera versión forzaba la herramienta con `tool_choice`, y los modelos recientes (como el
  `claude-sonnet-5-5` por omisión) responden 400 a eso. Lo encontré al contrastar la petición con la
  documentación oficial y lo corregí antes de la primera llamada real.
- Un recibo válido salía `revisar` porque yo marcaba la falta de moneda, y el modelo devolvía `$` en
  lugar de un código. Ahora solo se conservan códigos ISO y un símbolo no se adivina.
- Una fecha ambigua (`03/04/2026`) pasaba con un valor elegido por el modelo. Ahora el modelo copia la
  fecha como está impresa y el código decide.

**Para probarlo con tu propia llave:** `cp .env.example .env`, pon `EXTRACTOR=llm` y
`ANTHROPIC_API_KEY=...`, y arranca el servicio. No hay nada más que conectar.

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
| `app/fechas.py` | Interpretación de fechas impresas, con detección de ambigüedad |
| `app/errors.py`, `app/config.py` | Errores con su HTTP y configuración |
| `scripts/prueba_real.py` | Prueba de humo con un modelo real, con la API o con Claude Code |
| `CLAUDE.md` | Cómo dirijo a la IA con la que se construyó |
| `samples/` | Recibos sintéticos de ejemplo |

## Autor y contacto

Carlos Jiménez Hirashi. Para contactarme: cjhirashi@gmail.com o carlos@cjhirashi.com.
