# Definición de done: lo que falta para producción

Esto es una prueba técnica de pocas horas. Lo que sigue es lo que haría falta antes de ponerla a
procesar facturas de verdad. Lo marcado se hizo; lo demás, no.

## Calidad de la extracción
- [ ] Medir la exactitud por campo y la tasa de falsos `ok` con 30 a 50 recibos reales etiquetados.
- [ ] Fijar un umbral aceptable y una prueba que lo vigile en CI.
- [ ] Comparar modelos y medir el costo por documento.
- [ ] Decidir qué moneda asumir cuando el recibo no la imprime (hoy queda vacía).
- [ ] Pasar la salida del modelo a `strict` o a salidas estructuradas una vez probado el esquema con una
      llave real, y manejar con una alternativa los rechazos del modelo (hoy dan `salida_invalida`).
- [ ] Un segundo extractor (OCR o modelo propio) para cruzar lecturas en los casos dudosos.
- [ ] Verificar que cada valor extraído aparezca en el texto del documento (hoy solo se valida la
      aritmética y los campos, no que el modelo no haya inventado un valor coherente).

## Seguridad
- [ ] Autenticación y autorización en todos los endpoints (hoy no hay).
- [ ] Límite de peticiones y de gasto por cliente.
- [ ] Descarga por URL: fijar la dirección resuelta para evitar DNS rebinding.
- [ ] TLS delante del servicio; secretos en un gestor, con rotación.
- [ ] Imágenes base fijadas por digest, dependencias bloqueadas y escaneo de vulnerabilidades.
- [x] Sin llaves en el repositorio; `.env.example` sin valores.
- [x] Descarga por URL: solo http(s), puertos 80 y 443, direcciones públicas, redirecciones revalidadas.
- [x] El documento se trata como dato: el modelo recibe la orden de ignorar instrucciones en él.

## Datos y privacidad
- [ ] Acuerdo de tratamiento de datos con el proveedor de IA, o un modelo propio.
- [ ] Retención y borrado de documentos y extracciones; cifrado en reposo.
- [ ] No se guarda el documento original: añadirlo si se necesita auditar o reprocesar.

## Robustez
- [ ] Cola de trabajos y trabajadores aparte: hoy la extracción es síncrona dentro de la petición.
- [ ] Candado en la base (por ejemplo, bloqueo consultivo de PostgreSQL) para que varias instancias no
      paguen dos veces al modelo por el mismo archivo enviado a la vez, y migraciones para cambiar el
      esquema (hoy se crea al arrancar).
- [x] Un solo registro vigente por archivo, con candados en el proceso e índice único en la base.
- [x] Deduplicar por `sha256` (mismo archivo) y por proveedor + folio (misma factura).
- [ ] SQLite pasa a PostgreSQL con migraciones cuando haya más de una instancia.
- [ ] Reintentos con retroceso propio y circuito abierto si el proveedor falla seguido.
- [ ] Flujo para que una persona corrija lo que queda en `revisar`.
- [x] Plazo y reintentos configurables en la llamada al proveedor, y fallos traducidos a 502 o 504.
- [x] Todo fallo después de aceptar el documento queda guardado como `error`.

## Operación
- [ ] Métricas, alertas y registro centralizado con un identificador por petición.
- [ ] Dockerfile y despliegue.
- [ ] Prueba de humo en CI con la llave real del proveedor (hoy solo existe la corrida manual con
      Claude Code, `scripts/prueba_real_con_claude_code.py`, que no ejercita el SDK de Anthropic).
- [ ] Respaldos de la base con restauración ensayada.
- [x] Pruebas automatizadas y CI con formato, lint y pruebas.
