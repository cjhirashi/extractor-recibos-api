"""Caso de uso: de un documento a una extracción validada y guardada."""

import hashlib
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from app.errors import ErrorServicio, ExtraccionFallida
from app.extractor import ErrorProveedor, Extractor
from app.models import Hallazgo, Recibo, clave_factura, recibo_desde_dict
from app.storage import Extraccion, ExtraccionRepetida, Repositorio, ahora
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


class Procesador:
    """Extrae, valida y guarda documentos, sin duplicar el trabajo ni los registros.

    Los candados viven en este objeto, así que protegen dentro de un proceso. Entre procesos,
    el índice único de la base impide el registro doble; el segundo envío sí llama al modelo.
    """

    def __init__(self, extractor: Extractor, repositorio: Repositorio) -> None:
        """Recibe el extractor y el repositorio con los que trabajará."""
        self._extractor = extractor
        self._repositorio = repositorio
        self._candados: dict[str, list] = {}
        self._tabla_de_candados = threading.Lock()
        self._guardado = threading.Lock()

    @contextmanager
    def _candado_de(self, clave: str) -> Iterator[None]:
        """Un candado por clave; se descarta cuando nadie lo espera, para no crecer sin fin."""
        with self._tabla_de_candados:
            entrada = self._candados.setdefault(clave, [threading.Lock(), 0])
            entrada[1] += 1
        try:
            with entrada[0]:
                yield
        finally:
            with self._tabla_de_candados:
                entrada[1] -= 1
                if entrada[1] == 0:
                    del self._candados[clave]

    def procesar(
        self,
        contenido: bytes,
        archivo: str | None,
        reprocesar: bool = False,
        hoy: date | None = None,
    ) -> tuple[Extraccion, bool]:
        """Devuelve la extracción y si ya existía (`True`) en lugar de haberse hecho ahora.

        Un mismo archivo enviado varias veces a la vez se procesa una sola vez: los demás
        esperan y reciben ese resultado. Un fallo después de aceptar el documento se guarda.

        Raises:
            ErrorServicio: Si la entrada no es válida (nada se guarda).
            ExtraccionFallida: Si el proveedor falla o el documento no es un recibo (se guarda).
        """
        tipo = detectar_tipo(contenido)
        if tipo.startswith("image/") and len(contenido) > MAX_IMAGEN_BYTES:
            raise ErrorServicio(413, "imagen_demasiado_grande", "Una imagen admite hasta 5 MB.")
        sha256 = hashlib.sha256(contenido).hexdigest()
        with self._candado_de(sha256):
            if not reprocesar and (previa := self._repositorio.buscar_por_sha256(sha256)):
                return previa, True
            base = {
                "id": str(uuid.uuid4()),
                "creado_en": ahora(),
                "archivo": archivo,
                "sha256": sha256,
            }
            resultado = self._leer(contenido, tipo, base)
            costo = {
                "modelo": resultado.modelo,
                "tokens_entrada": resultado.tokens_entrada,
                "tokens_salida": resultado.tokens_salida,
            }
            if resultado.datos.get("es_recibo") is not True:
                raise self._fallo(
                    base | costo,
                    422,
                    "documento_no_reconocido",
                    "El documento no parece un recibo ni una factura.",
                )
            recibo, hallazgos = recibo_desde_dict(resultado.datos)
            hallazgos += validar(recibo, hoy)
            # Buscar el folio y guardar van juntos: si no, dos facturas iguales a la vez no se ven.
            with self._guardado:
                hallazgos += self._duplicado(recibo)
                extraccion = Extraccion(
                    **base, **costo, estado=calcular_estado(hallazgos), recibo=recibo,
                    hallazgos=hallazgos,
                )  # fmt: skip
                try:
                    self._repositorio.guardar(extraccion, reproceso=reprocesar)
                except ExtraccionRepetida:
                    # Otro proceso guardó este mismo archivo mientras tanto.
                    return self._repositorio.buscar_por_sha256(sha256) or extraccion, True
            return extraccion, False

    def _leer(self, contenido: bytes, tipo: str, base: dict):
        """Llama al extractor; un fallo del proveedor se guarda como extracción `error`."""
        try:
            return self._extractor.extraer(contenido, tipo)
        except ErrorProveedor as error:
            raise self._fallo(base, error.http, error.codigo, str(error)) from error

    def _fallo(self, datos: dict, http: int, codigo: str, mensaje: str) -> ExtraccionFallida:
        """Guarda la extracción como `error` y devuelve la excepción que la reporta."""
        fallida = Extraccion(**datos, estado="error", error={"codigo": codigo, "mensaje": mensaje})
        self._repositorio.guardar(fallida)
        return ExtraccionFallida(http, fallida)

    def _duplicado(self, recibo: Recibo) -> list[Hallazgo]:
        """Marca la factura cuyo proveedor y folio ya se extrajeron antes.

        No se rechaza: un folio mal leído parecería un duplicado sin serlo. Una persona decide,
        con el `id` de la extracción original a la vista.
        """
        clave = clave_factura(recibo)
        original = self._repositorio.buscar_por_factura(clave) if clave else None
        if original is None:
            return []
        return [
            Hallazgo(
                codigo="FOLIO_DUPLICADO",
                nivel="critico",
                campo="folio",
                mensaje=(
                    f"El folio {recibo.folio} de {recibo.proveedor} ya se extrajo antes "
                    f"(extracción {original.id})."
                ),
            )
        ]
