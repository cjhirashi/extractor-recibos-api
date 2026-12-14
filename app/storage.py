"""Persistencia de las extracciones en SQLite."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from app.models import Hallazgo, Recibo, clave_factura

EstadoExtraccion = Literal["ok", "revisar", "error"]

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS extracciones (
    id TEXT PRIMARY KEY,
    creado_en TEXT NOT NULL,
    archivo TEXT,
    sha256 TEXT NOT NULL,
    clave_factura TEXT,
    reproceso INTEGER NOT NULL DEFAULT 0,
    estado TEXT NOT NULL CHECK (estado IN ('ok', 'revisar', 'error')),
    recibo TEXT,
    hallazgos TEXT NOT NULL,
    error TEXT,
    modelo TEXT,
    tokens_entrada INTEGER,
    tokens_salida INTEGER
);
CREATE INDEX IF NOT EXISTS extracciones_estado_creado ON extracciones (estado, creado_en DESC);
-- Un archivo tiene a lo más una extracción vigente. Los errores y los reprocesos pedidos
-- a propósito quedan fuera.
CREATE UNIQUE INDEX IF NOT EXISTS extracciones_sha256_vigente ON extracciones (sha256)
    WHERE estado != 'error' AND reproceso = 0;
CREATE INDEX IF NOT EXISTS extracciones_clave_factura ON extracciones (clave_factura);
"""


def ahora() -> str:
    """Hora actual en UTC, en ISO 8601."""
    return datetime.now(UTC).isoformat(timespec="seconds")


class Extraccion(BaseModel):
    """El registro de haber procesado un documento."""

    id: str
    creado_en: str
    archivo: str | None = None
    sha256: str
    estado: EstadoExtraccion
    recibo: Recibo | None = None
    hallazgos: list[Hallazgo] = []
    error: dict[str, str] | None = None
    modelo: str | None = None
    tokens_entrada: int | None = None
    tokens_salida: int | None = None


class ExtraccionRepetida(Exception):
    """Ya hay una extracción vigente de ese mismo archivo."""


class Repositorio:
    """Guarda y consulta extracciones. Abre una conexión por operación: es simple y segura
    cuando varios hilos atienden peticiones."""

    def __init__(self, ruta: str) -> None:
        """Crea la base y su tabla si no existen."""
        self._ruta = ruta
        if ruta != ":memory:":
            Path(ruta).parent.mkdir(parents=True, exist_ok=True)
        with closing(self._conectar()) as conexion, conexion:
            conexion.executescript(_ESQUEMA)

    def _conectar(self) -> sqlite3.Connection:
        conexion = sqlite3.connect(self._ruta)
        conexion.row_factory = sqlite3.Row
        return conexion

    def guardar(self, extraccion: Extraccion, reproceso: bool = False) -> None:
        """Inserta una extracción.

        Raises:
            ExtraccionRepetida: Si ya hay una vigente del mismo archivo (salvo `reproceso`).
        """
        try:
            self._insertar(extraccion, reproceso)
        except sqlite3.IntegrityError as error:
            if "sha256" in str(error):
                raise ExtraccionRepetida(extraccion.sha256) from error
            raise

    def _insertar(self, extraccion: Extraccion, reproceso: bool) -> None:
        with closing(self._conectar()) as conexion, conexion:
            conexion.execute(
                "INSERT INTO extracciones VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    extraccion.id,
                    extraccion.creado_en,
                    extraccion.archivo,
                    extraccion.sha256,
                    clave_factura(extraccion.recibo) if extraccion.recibo else None,
                    int(reproceso),
                    extraccion.estado,
                    extraccion.recibo.model_dump_json() if extraccion.recibo else None,
                    json.dumps([h.model_dump() for h in extraccion.hallazgos]),
                    json.dumps(extraccion.error) if extraccion.error else None,
                    extraccion.modelo,
                    extraccion.tokens_entrada,
                    extraccion.tokens_salida,
                ),
            )

    def obtener(self, id_: str) -> Extraccion | None:
        """Devuelve la extracción con ese id, o `None`."""
        with closing(self._conectar()) as conexion:
            fila = conexion.execute("SELECT * FROM extracciones WHERE id = ?", (id_,)).fetchone()
        return _desde_fila(fila) if fila else None

    def buscar_por_sha256(self, sha256: str) -> Extraccion | None:
        """La extracción más reciente de ese mismo archivo que no terminó en `error`.

        Un `error` no cuenta: el fallo pudo ser transitorio y conviene volver a intentarlo.
        """
        with closing(self._conectar()) as conexion:
            fila = conexion.execute(
                "SELECT * FROM extracciones WHERE sha256 = ? AND estado != 'error' "
                "ORDER BY creado_en DESC LIMIT 1",
                (sha256,),
            ).fetchone()
        return _desde_fila(fila) if fila else None

    def buscar_por_factura(self, clave: str) -> Extraccion | None:
        """La primera extracción, sin contar errores, de la factura con esa clave."""
        with closing(self._conectar()) as conexion:
            fila = conexion.execute(
                "SELECT * FROM extracciones WHERE clave_factura = ? AND estado != 'error' "
                "ORDER BY creado_en ASC, id LIMIT 1",
                (clave,),
            ).fetchone()
        return _desde_fila(fila) if fila else None

    def listar(
        self, estado: EstadoExtraccion | None = None, limit: int = 20, offset: int = 0
    ) -> tuple[list[Extraccion], int]:
        """Devuelve una página, de la más reciente a la más antigua, y el total que coincide."""
        donde, parametros = ("WHERE estado = ?", [estado]) if estado else ("", [])
        with closing(self._conectar()) as conexion:
            total = conexion.execute(
                f"SELECT COUNT(*) FROM extracciones {donde}", parametros
            ).fetchone()[0]
            filas = conexion.execute(
                f"SELECT * FROM extracciones {donde} ORDER BY creado_en DESC, id LIMIT ? OFFSET ?",
                [*parametros, limit, offset],
            ).fetchall()
        return [_desde_fila(f) for f in filas], total


def _desde_fila(fila: sqlite3.Row) -> Extraccion:
    datos: dict[str, Any] = dict(fila)
    datos.pop("clave_factura")
    datos.pop("reproceso")
    datos["recibo"] = json.loads(datos["recibo"]) if datos["recibo"] else None
    datos["hallazgos"] = json.loads(datos["hallazgos"])
    datos["error"] = json.loads(datos["error"]) if datos["error"] else None
    return Extraccion(**datos)
