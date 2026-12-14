"""Prueba de humo con un modelo real: pasa cada muestra de `samples/` por el mismo `Procesador`.

Comprueba que el modelo lee los recibos y que la validación decide como se espera.

Uso:
    ANTHROPIC_API_KEY=... python scripts/prueba_real.py --con api
    python scripts/prueba_real.py --con claude-code   # sin llave: usa `claude -p` (suscripción)

`--con api` ejercita la ruta real del servicio (`EXTRACTOR=llm`: el SDK de Anthropic con el PDF en
base64 y la herramienta). `--con claude-code` solo prueba la lectura del modelo y la validación.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.config import Settings  # noqa: E402
from app.errors import ExtraccionFallida  # noqa: E402
from app.extractor import (  # noqa: E402
    INSTRUCCIONES,
    ErrorProveedor,
    ExtractorAnthropic,
    Resultado,
    SalidaInvalida,
)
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


def crear_extractor(con: str):
    """El extractor de la prueba: la API real o Claude Code."""
    if con == "claude-code":
        return ExtractorClaudeCode()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Falta ANTHROPIC_API_KEY. Sin llave, usa --con claude-code.")
    return ExtractorAnthropic.desde_config(
        Settings(extractor="llm", anthropic_api_key=os.environ["ANTHROPIC_API_KEY"])
    )


def main() -> int:
    """Corre las muestras y devuelve 0 si todas dieron el estado esperado."""
    lectura = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    lectura.add_argument("--con", choices=["api", "claude-code"], required=True)
    with tempfile.TemporaryDirectory() as carpeta:
        extractor = crear_extractor(lectura.parse_args().con)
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
