"""Caso de uso: de un documento a una extracción validada y guardada."""

import hashlib
import uuid
from datetime import date

from app.errors import ErrorServicio, ExtraccionFallida
from app.extractor import ErrorProveedor, Extractor
from app.models import recibo_desde_dict
from app.storage import Extraccion, Repositorio, ahora
from app.validation import calcular_estado, validar

_FIRMAS = (
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)
MAX_IMAGEN_BYTES = 5 * 1024 * 1024  # límite de imágenes del proveedor


def detectar_tipo(contenido: bytes) -> str:
    """Tipo MIME según los primeros bytes; no se confía en lo que diga el cliente.

    Raises:
        ErrorServicio: 415 si no es PDF ni una imagen admitida.
    """
    for firma, tipo in _FIRMAS:
        if contenido.startswith(firma):
            return tipo
    if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
        return "image/webp"
    raise ErrorServicio(415, "tipo_no_admitido", "Solo se admiten PDF, PNG, JPEG, WEBP y GIF.")


def extraccion_previa(contenido: bytes, repositorio: Repositorio) -> Extraccion | None:
    """La extracción ya hecha de este mismo archivo, si hay una que no sea `error`.

    Sirve para no pagar dos veces por el mismo documento.
    """
    return repositorio.buscar_por_sha256(hashlib.sha256(contenido).hexdigest())


def procesar(
    contenido: bytes,
    archivo: str | None,
    extractor: Extractor,
    repositorio: Repositorio,
    hoy: date | None = None,
) -> Extraccion:
    """Extrae, valida y guarda. Un fallo después de aceptar el documento también se guarda.

    Raises:
        ErrorServicio: Si la entrada no es válida (nada se guarda).
        ExtraccionFallida: Si el proveedor falla o el documento no es un recibo (se guarda).
    """
    tipo = detectar_tipo(contenido)
    if tipo.startswith("image/") and len(contenido) > MAX_IMAGEN_BYTES:
        raise ErrorServicio(413, "imagen_demasiado_grande", "Una imagen admite hasta 5 MB.")
    base = {
        "id": str(uuid.uuid4()),
        "creado_en": ahora(),
        "archivo": archivo,
        "sha256": hashlib.sha256(contenido).hexdigest(),
    }
    try:
        resultado = extractor.extraer(contenido, tipo)
    except ErrorProveedor as error:
        fallida = Extraccion(
            **base, estado="error", error={"codigo": error.codigo, "mensaje": str(error)}
        )
        repositorio.guardar(fallida)
        raise ExtraccionFallida(error.http, fallida) from error

    costo = {
        "modelo": resultado.modelo,
        "tokens_entrada": resultado.tokens_entrada,
        "tokens_salida": resultado.tokens_salida,
    }
    if resultado.datos.get("es_recibo") is not True:
        fallida = Extraccion(
            **base,
            **costo,
            estado="error",
            error={
                "codigo": "documento_no_reconocido",
                "mensaje": "El documento no parece un recibo ni una factura.",
            },
        )
        repositorio.guardar(fallida)
        raise ExtraccionFallida(422, fallida)

    recibo, hallazgos = recibo_desde_dict(resultado.datos)
    hallazgos += validar(recibo, hoy)
    extraccion = Extraccion(
        **base, **costo, estado=calcular_estado(hallazgos), recibo=recibo, hallazgos=hallazgos
    )
    repositorio.guardar(extraccion)
    return extraccion
