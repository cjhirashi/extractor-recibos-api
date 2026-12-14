"""Reglas que deciden si un recibo extraído se puede dar por bueno.

La IA propone y este módulo decide: nada de aquí llama a un modelo.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from app.fechas import FechaAmbigua, interpretar_fecha
from app.models import Hallazgo, Recibo

TOLERANCIA = Decimal("0.01")
Estado = Literal["ok", "revisar"]


def _critico(codigo: str, campo: str | None, mensaje: str) -> Hallazgo:
    return Hallazgo(codigo=codigo, nivel="critico", campo=campo, mensaje=mensaje)


def _aviso(codigo: str, campo: str | None, mensaje: str) -> Hallazgo:
    return Hallazgo(codigo=codigo, nivel="aviso", campo=campo, mensaje=mensaje)


def _distintos(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) > TOLERANCIA


def _campos_obligatorios(recibo: Recibo) -> list[Hallazgo]:
    hallazgos = []
    for campo in ("proveedor", "folio", "fecha", "total"):
        if getattr(recibo, campo) is None:
            hallazgos.append(_critico("CAMPO_FALTANTE", campo, f"Falta el campo {campo}."))
    if not recibo.conceptos:
        hallazgos.append(_critico("CAMPO_FALTANTE", "conceptos", "No hay conceptos."))
    # La moneda es opcional: muchos recibos no la imprimen y exigirla mandaría todo a revisión.
    if recibo.moneda is not None and not (len(recibo.moneda) == 3 and recibo.moneda.isalpha()):
        hallazgos.append(_aviso("MONEDA_INVALIDA", "moneda", f"Moneda no ISO: {recibo.moneda}."))
    return hallazgos


def _fecha(recibo: Recibo, hoy: date) -> list[Hallazgo]:
    if recibo.fecha is None:
        return []
    try:
        fecha = interpretar_fecha(recibo.fecha)
    except FechaAmbigua:
        return [_critico("FECHA_AMBIGUA", "fecha", f"La fecha {recibo.fecha} admite dos lecturas.")]
    except ValueError:
        return [_critico("FECHA_INVALIDA", "fecha", f"No se pudo leer la fecha: {recibo.fecha}.")]
    if fecha > hoy:
        return [_aviso("FECHA_FUTURA", "fecha", f"La fecha {fecha} es posterior a hoy.")]
    return []


def _conceptos(recibo: Recibo) -> list[Hallazgo]:
    hallazgos = []
    for i, concepto in enumerate(recibo.conceptos):
        campo = f"conceptos[{i}]"
        if concepto.importe is None:
            hallazgos.append(
                _critico("CONCEPTO_INCOMPLETO", campo, "El concepto no tiene importe.")
            )
        elif concepto.cantidad is not None and concepto.precio_unitario is not None:
            esperado = concepto.cantidad * concepto.precio_unitario
            if _distintos(esperado, concepto.importe):
                hallazgos.append(
                    _aviso(
                        "CONCEPTO_NO_CUADRA",
                        campo,
                        f"cantidad por precio da {esperado:.2f} y el importe es "
                        f"{concepto.importe:.2f}.",
                    )
                )
    return hallazgos


def _cuentas(recibo: Recibo) -> list[Hallazgo]:
    importes = [c.importe for c in recibo.conceptos]
    if not importes or any(i is None for i in importes):
        return []
    hallazgos = []
    suma = sum(importes, Decimal("0"))
    base = suma
    if recibo.subtotal is not None:
        if _distintos(suma, recibo.subtotal):
            hallazgos.append(
                _critico(
                    "SUMA_NO_CUADRA",
                    "subtotal",
                    f"Los conceptos suman {suma:.2f} y el subtotal es {recibo.subtotal:.2f}.",
                )
            )
        base = recibo.subtotal
    if recibo.total is not None:
        esperado = base + (recibo.impuestos or Decimal("0"))
        if _distintos(esperado, recibo.total):
            hallazgos.append(
                _critico(
                    "TOTAL_NO_CUADRA",
                    "total",
                    f"Se esperaba un total de {esperado:.2f} y el recibo dice {recibo.total:.2f}.",
                )
            )
    return hallazgos


def validar(recibo: Recibo, hoy: date | None = None) -> list[Hallazgo]:
    """Devuelve todos los hallazgos del recibo; una lista vacía significa que no hay objeciones."""
    hoy = hoy or date.today()
    hallazgos = _campos_obligatorios(recibo) + _fecha(recibo, hoy) + _conceptos(recibo)
    hallazgos += _cuentas(recibo)
    if recibo.total is not None and recibo.total <= 0:
        hallazgos.append(_critico("TOTAL_NO_POSITIVO", "total", "El total no es mayor que cero."))
    return hallazgos


def calcular_estado(hallazgos: list[Hallazgo]) -> Estado:
    """`ok` solo si no hay ningún hallazgo; ante cualquier duda, `revisar`."""
    return "revisar" if hallazgos else "ok"
