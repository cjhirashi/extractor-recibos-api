"""Prueba de humo con el proveedor real: pasa cada muestra de `samples/` por el `Procesador`.

Usa la misma ruta que el servicio con `EXTRACTOR=llm`: el SDK de Anthropic, el PDF en base64 y la
herramienta `registrar_recibo`. Comprueba que el modelo lee los recibos y que la validación decide
como se espera. Gasta unos centavos.

Uso: ANTHROPIC_API_KEY=... python scripts/prueba_real.py
"""

import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.config import Settings  # noqa: E402
from app.errors import ExtraccionFallida  # noqa: E402
from app.extractor import ExtractorAnthropic  # noqa: E402
from app.service import Procesador  # noqa: E402
from app.storage import Repositorio  # noqa: E402

ESPERADO = {
    "recibo_valido.pdf": "ok",
    "total_incorrecto.pdf": "revisar",
    "sin_fecha.pdf": "revisar",
    "fecha_ambigua.pdf": "revisar",
    "total_ilegible.pdf": "revisar",
    "no_es_recibo.pdf": "error",
}


def main() -> int:
    """Corre las muestras y devuelve 0 si todas dieron el estado esperado."""
    llave = os.environ.get("ANTHROPIC_API_KEY")
    if not llave:
        sys.exit("Falta ANTHROPIC_API_KEY.")
    extractor = ExtractorAnthropic.desde_config(Settings(extractor="llm", anthropic_api_key=llave))
    fallos = 0
    with tempfile.TemporaryDirectory() as carpeta:
        for numero, (nombre, esperado) in enumerate(ESPERADO.items()):
            # Una base por muestra: todas comparten proveedor y folio y se marcarían duplicadas.
            repositorio = Repositorio(str(Path(carpeta) / f"prueba{numero}.db"))
            contenido = (RAIZ / "samples" / nombre).read_bytes()
            try:
                extraccion, _ = Procesador(extractor, repositorio).procesar(contenido, nombre)
            except ExtraccionFallida as fallida:
                estado, codigos = "error", [fallida.codigo]
            else:
                estado = extraccion.estado
                codigos = [h.codigo for h in extraccion.hallazgos]
            marca = "OK " if estado == esperado else "DIF"
            fallos += estado != esperado
            print(f"{marca} {nombre:22} esperado={esperado:8} obtenido={estado:8} {codigos}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
