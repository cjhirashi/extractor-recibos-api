"""Prueba de humo con un modelo real, sin llave de API: usa Claude Code (suscripción).

Pasa cada muestra de `samples/` por el mismo `procesar` que usa la API, con un extractor que le
pide la lectura a `claude -p`. Comprueba que el modelo lee los recibos y que la validación
decide como se espera. No prueba la llamada del SDK de Anthropic (documento en base64 y
herramienta forzada): eso solo se prueba con una llave, con `EXTRACTOR=llm`.

Uso: python scripts/prueba_real_con_claude_code.py
"""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.errors import ExtraccionFallida  # noqa: E402
from app.extractor import INSTRUCCIONES, ErrorProveedor, Resultado, SalidaInvalida  # noqa: E402
from app.service import Procesador  # noqa: E402
from app.storage import Repositorio  # noqa: E402

CAMPOS = "es_recibo, proveedor, folio, fecha, moneda, subtotal, impuestos, total, conceptos"
ESPERADO = {
    "recibo_valido.pdf": "ok",
    "total_incorrecto.pdf": "revisar",
    "sin_fecha.pdf": "revisar",
    "fecha_ambigua.pdf": "revisar",
    "total_ilegible.pdf": "revisar",
    "no_es_recibo.pdf": "error",
}


class ExtractorClaudeCode:
    """Lee el documento con `claude -p`, con solo la herramienta de lectura."""

    def extraer(self, contenido: bytes, tipo: str) -> Resultado:
        """Escribe el documento en una carpeta temporal y le pide a Claude Code el JSON."""
        with tempfile.TemporaryDirectory() as carpeta:
            (Path(carpeta) / "documento.pdf").write_bytes(contenido)
            peticion = (
                f"{INSTRUCCIONES}\nLee el archivo documento.pdf y responde SOLO con un objeto "
                f"JSON con las claves: {CAMPOS}. conceptos es una lista de objetos con "
                "descripcion, cantidad, precio_unitario e importe."
            )
            try:
                salida = subprocess.run(
                    ["claude", "-p", peticion, "--allowedTools", "Read", "--max-turns", "4"],
                    cwd=carpeta,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=True,
                ).stdout
            except (subprocess.SubprocessError, OSError) as error:
                raise ErrorProveedor(f"Claude Code falló: {error}") from error
        coincidencia = re.search(r"\{.*\}", salida, re.DOTALL)
        if coincidencia is None:
            raise SalidaInvalida("Claude Code no devolvió un JSON.")
        try:
            return Resultado(datos=json.loads(coincidencia.group(0)), modelo="claude-code")
        except json.JSONDecodeError as error:
            raise SalidaInvalida("El JSON devuelto no es válido.") from error


def main() -> int:
    """Corre las muestras y devuelve 0 si todas dieron el estado esperado."""
    with tempfile.TemporaryDirectory() as carpeta:
        extractor = ExtractorClaudeCode()
        fallos = 0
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
