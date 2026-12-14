"""Interpretación de fechas tal como vienen impresas en el recibo.

El modelo copia la fecha sin convertirla; aquí se decide qué día es y se detecta cuando cabe más
de una lectura (`03/04/2026` es 3 de abril o 4 de marzo). Una fecha ambigua nunca se adivina.
"""

import re
from datetime import date

MESES = {
    "ene": 1, "enero": 1, "feb": 2, "febrero": 2, "mar": 3, "marzo": 3, "abr": 4, "abril": 4,
    "may": 5, "mayo": 5, "jun": 6, "junio": 6, "jul": 7, "julio": 7, "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "septiembre": 9, "oct": 10, "octubre": 10, "nov": 11,
    "noviembre": 11, "dic": 12, "diciembre": 12,
}  # fmt: skip
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_NUMERICA = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$")
_CON_MES = re.compile(r"^(\d{1,2})\s+(?:de\s+)?([a-záéíóú]+)\.?\s+(?:de\s+)?(\d{4})$", re.I)


class FechaAmbigua(ValueError):
    """La fecha admite dos lecturas distintas (día y mes intercambiables)."""


def interpretar_fecha(texto: str) -> date:
    """Convierte el texto de una fecha a `date`.

    Raises:
        FechaAmbigua: Si día y mes pueden leerse en cualquier orden y dan fechas distintas.
        ValueError: Si no es una fecha reconocible.
    """
    texto = texto.strip()
    if coincidencia := _ISO.match(texto):
        anio, mes, dia = map(int, coincidencia.groups())
    elif coincidencia := _CON_MES.match(texto):
        dia, nombre, anio = int(coincidencia[1]), coincidencia[2].lower(), int(coincidencia[3])
        if nombre not in MESES:
            raise ValueError(f"mes desconocido: {nombre}")
        mes = MESES[nombre]
    elif coincidencia := _NUMERICA.match(texto):
        primero, segundo, anio = (int(g) for g in coincidencia.groups())
        if primero > 12 and segundo <= 12:
            dia, mes = primero, segundo
        elif segundo > 12 and primero <= 12:
            mes, dia = primero, segundo
        elif primero == segundo:
            dia = mes = primero
        elif primero <= 12 and segundo <= 12:
            raise FechaAmbigua(f"{texto} puede ser día/mes o mes/día")
        else:
            raise ValueError(f"fecha imposible: {texto}")
    else:
        raise ValueError(f"fecha no reconocida: {texto}")
    return date(anio, mes, dia)
