"""Modelos del recibo y lectura tolerante de lo que devuelve el modelo de IA."""

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel

from app.fechas import interpretar_fecha

CENTAVOS = Decimal("0.01")
_COMA_DECIMAL = re.compile(r"^-?\d{1,3}(\.\d{3})*,\d{1,2}$")


class Concepto(BaseModel):
    """Una línea del recibo."""

    descripcion: str | None = None
    cantidad: Decimal | None = None
    precio_unitario: Decimal | None = None
    importe: Decimal | None = None


class Recibo(BaseModel):
    """Los datos que el servicio devuelve. Todo es opcional: lo que falte lo marca la validación."""

    proveedor: str | None = None
    folio: str | None = None
    fecha: str | None = None
    moneda: str | None = None
    subtotal: Decimal | None = None
    impuestos: Decimal | None = None
    total: Decimal | None = None
    conceptos: list[Concepto] = []


class Hallazgo(BaseModel):
    """Un problema detectado por una regla."""

    codigo: str
    nivel: Literal["critico", "aviso"]
    campo: str | None = None
    mensaje: str


def normalizar_importe(valor: Any, centavos: bool = True) -> Decimal | None:
    """Convierte un importe a `Decimal`; `None` si no hay valor.

    Con `centavos` redondea a dos decimales. Una cantidad (1.125 kg) no se redondea.

    Acepta números, `"1160.5"`, `"$1,160.50"` y la forma con coma decimal `"1.160,50"`.

    Raises:
        ValueError: Si el valor no se puede interpretar como importe.
    """
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, bool):
        raise ValueError("un booleano no es un importe")
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    if _COMA_DECIMAL.match(texto):
        texto = texto.replace(".", "").replace(",", ".")
    else:
        texto = texto.replace(",", "")
    try:
        numero = Decimal(texto)
    except InvalidOperation as error:
        raise ValueError(f"importe no interpretable: {valor!r}") from error
    if not numero.is_finite():
        raise ValueError(f"importe no finito: {valor!r}")
    return numero.quantize(CENTAVOS, rounding=ROUND_HALF_UP) if centavos else numero


def _texto(valor: Any) -> str | None:
    """Devuelve el texto sin espacios sobrantes, o `None` si queda vacío."""
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def _moneda(texto: str | None) -> str | None:
    """El código ISO de tres letras en mayúsculas, o `None`.

    Un símbolo como `$` es ambiguo (pesos, dólares) y no se adivina; como la moneda es opcional,
    no se marca: simplemente no se informa.
    """
    if texto is not None and len(texto) == 3 and texto.isalpha():
        return texto.upper()
    return None


def _fecha_iso(texto: str | None) -> str | None:
    """La fecha en AAAA-MM-DD si se puede interpretar; si no, el texto original.

    Conservar el texto deja que `validar` explique por qué no se pudo (ambigua o inválida).
    """
    if texto is None:
        return None
    try:
        return interpretar_fecha(texto).isoformat()
    except ValueError:
        return texto


def recibo_desde_dict(datos: dict[str, Any]) -> tuple[Recibo, list[Hallazgo]]:
    """Arma un `Recibo` desde la salida del modelo sin fallar por un valor raro.

    Un importe que no se puede leer queda en `None` y genera un hallazgo crítico, en vez de
    perderse en silencio.
    """
    hallazgos: list[Hallazgo] = []

    def importe(valor: Any, campo: str, centavos: bool = True) -> Decimal | None:
        try:
            return normalizar_importe(valor, centavos)
        except ValueError:
            hallazgos.append(
                Hallazgo(
                    codigo="IMPORTE_INVALIDO",
                    nivel="critico",
                    campo=campo,
                    mensaje=f"El valor de {campo} no es un importe: {valor!r}.",
                )
            )
            return None

    conceptos = []
    for i, bruto in enumerate(datos.get("conceptos") or []):
        if not isinstance(bruto, dict):
            continue
        conceptos.append(
            Concepto(
                descripcion=_texto(bruto.get("descripcion")),
                cantidad=importe(bruto.get("cantidad"), f"conceptos[{i}].cantidad", centavos=False),
                precio_unitario=importe(
                    bruto.get("precio_unitario"), f"conceptos[{i}].precio_unitario"
                ),
                importe=importe(bruto.get("importe"), f"conceptos[{i}].importe"),
            )
        )
    moneda = _moneda(_texto(datos.get("moneda")))
    recibo = Recibo(
        proveedor=_texto(datos.get("proveedor")),
        folio=_texto(datos.get("folio")),
        fecha=_fecha_iso(_texto(datos.get("fecha"))),
        moneda=moneda,
        subtotal=importe(datos.get("subtotal"), "subtotal"),
        impuestos=importe(datos.get("impuestos"), "impuestos"),
        total=importe(datos.get("total"), "total"),
        conceptos=conceptos,
    )
    return recibo, hallazgos


def _alfanumerico(texto: str) -> str:
    """Minúsculas, sin acentos y solo letras y dígitos, para que dos grafías igualen."""
    sin_acentos = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sin_acentos.lower())


def clave_factura(recibo: Recibo) -> str | None:
    """Identifica una factura: el folio es único por emisor, no en general.

    Combina proveedor y folio normalizados (sin acentos, espacios, guiones ni ceros a la izquierda
    del folio). `None` si falta alguno de los dos, porque entonces no se puede afirmar nada.
    """
    if recibo.proveedor is None or recibo.folio is None:
        return None
    proveedor = _alfanumerico(recibo.proveedor)
    folio = _alfanumerico(recibo.folio).lstrip("0")
    return f"{proveedor}|{folio}" if proveedor and folio else None
