"""Descarga de un documento por URL, sin dejar que el cliente alcance la red interna (SSRF)."""

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import unquote, urljoin, urlsplit

import httpx

from app.errors import ErrorServicio

PUERTOS_PERMITIDOS = {80, 443}
MAX_REDIRECCIONES = 3
Resolutor = Callable[..., list]


def _es_publica(direccion: str) -> bool:
    """Una dirección IPv6 con zona (`fe80::1%eth0`) se evalúa sin la zona."""
    try:
        return ipaddress.ip_address(direccion.split("%")[0]).is_global
    except ValueError:
        return False


def _validar(url: str, resolutor: Resolutor) -> None:
    """Acepta solo http(s) sin credenciales, a un puerto permitido y a direcciones públicas."""
    try:
        partes = urlsplit(url)
        puerto = partes.port
    except ValueError as error:
        raise ErrorServicio(422, "url_invalida", "La URL no es válida.") from error
    if partes.scheme not in ("http", "https") or not partes.hostname:
        raise ErrorServicio(422, "url_invalida", "La URL debe ser http o https.")
    if partes.username or partes.password:
        raise ErrorServicio(422, "url_invalida", "La URL no puede llevar credenciales.")
    if puerto is not None and puerto not in PUERTOS_PERMITIDOS:
        raise ErrorServicio(422, "url_no_permitida", "Solo se permiten los puertos 80 y 443.")
    try:
        direcciones = {info[4][0] for info in resolutor(partes.hostname, puerto or 443)}
    except OSError as error:
        raise ErrorServicio(422, "url_invalida", "No se pudo resolver el servidor.") from error
    if not direcciones or not all(_es_publica(d) for d in direcciones):
        raise ErrorServicio(422, "url_no_permitida", "La URL apunta a una dirección no pública.")


def descargar(
    url: str,
    max_bytes: int,
    timeout_s: float,
    cliente: httpx.Client | None = None,
    resolutor: Resolutor = socket.getaddrinfo,
) -> tuple[bytes, str | None]:
    """Baja el documento y devuelve su contenido y un nombre de archivo.

    Las redirecciones se siguen a mano para validar cada destino. No se confía en el tipo
    que declare el servidor: el tipo real se decide después con los primeros bytes.

    Raises:
        ErrorServicio: 422 si la URL no es admisible, 413 si pesa de más, 502 o 504 si falla.
    """
    propio = cliente is None
    cliente = cliente or httpx.Client(timeout=timeout_s, follow_redirects=False)
    try:
        actual = url
        for _ in range(MAX_REDIRECCIONES + 1):
            _validar(actual, resolutor)
            with cliente.stream("GET", actual) as respuesta:
                if respuesta.is_redirect:
                    destino = respuesta.headers.get("location")
                    if not destino:
                        raise ErrorServicio(502, "descarga_fallida", "Redirección sin destino.")
                    actual = urljoin(actual, destino)
                    continue
                if respuesta.status_code != 200:
                    raise ErrorServicio(
                        502, "descarga_fallida", f"El servidor respondió {respuesta.status_code}."
                    )
                contenido = bytearray()
                for trozo in respuesta.iter_bytes():
                    contenido += trozo
                    if len(contenido) > max_bytes:
                        raise ErrorServicio(
                            413, "archivo_demasiado_grande", "El archivo pesa de más."
                        )
                nombre = unquote(urlsplit(actual).path.rsplit("/", 1)[-1]) or None
                return bytes(contenido), nombre
        raise ErrorServicio(502, "descarga_fallida", "Demasiadas redirecciones.")
    except httpx.TimeoutException as error:
        raise ErrorServicio(504, "descarga_timeout", "La descarga tardó demasiado.") from error
    except httpx.HTTPError as error:
        raise ErrorServicio(
            502, "descarga_fallida", "No se pudo descargar el documento."
        ) from error
    finally:
        if propio:
            cliente.close()
