# CLAUDE.md

Microservicio que extrae datos de recibos y facturas con un modelo de IA, los valida con código
y los expone por API. Principio: **la IA propone, el código decide.**

## Comandos
- Instalar: `pip install -e ".[dev]"`
- Todo junto (formato, lint y pruebas): `./check.sh`
- Arrancar sin llave: `EXTRACTOR=fake uvicorn app.main:create_app --factory --reload`

## Mapa
- `app/extractor.py`: llama al modelo. Solo transcribe; no calcula ni corrige.
- `app/models.py`: el recibo y la lectura tolerante de importes (`Decimal`).
- `app/validation.py`: las reglas que fijan `ok` o `revisar`. Aquí vive la decisión.
- `app/service.py`: el caso de uso, de documento a extracción guardada.
- `app/storage.py`: SQLite. `app/fetcher.py`: descarga por URL con protección SSRF.
- `app/main.py`: rutas. No decide nada de negocio.

## Reglas
1. El dinero va en `Decimal`, nunca en `float`. La cantidad no se redondea a centavos.
2. El resultado del modelo nunca se da por bueno: pasa por `validar`. Ante la duda, `revisar`.
3. Una regla nueva es una función en `validation.py` con su prueba; no se añaden `if` en las rutas.
4. Los fallos del proveedor son `ErrorProveedor` (con su código HTTP) y se guardan como `error`.
5. Las pruebas no llaman a la red ni al proveedor: usan `ExtractorFalso` o un transporte simulado.
6. Sin llaves ni datos reales en el repositorio. `.env` no se lee ni se imprime.
7. Docstrings y comentarios en español; el comentario explica el porqué.

## Cómo trabajo
Un cambio, un commit pequeño con mensaje convencional (`feat`, `fix`, `test`, `docs`). Escribo la
prueba junto con el código y no hago commit si `./check.sh` falla. No añado dependencias sin
justificarlas. No hago `git push` ni `git reset --hard` sin que me lo pidan.
