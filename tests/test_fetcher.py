"""Pruebas de la descarga por URL: transporte y DNS simulados, sin red."""

import httpx
import pytest

from app.errors import ErrorServicio
from app.fetcher import descargar

PUBLICA = [(0, 0, 0, "", ("93.184.216.34", 0))]


def resolver_a(ip: str):
    return lambda host, puerto: [(0, 0, 0, "", (ip, 0))]


def cliente(manejador) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(manejador), follow_redirects=False)


def bajar(url, manejador=None, max_bytes=1000, resolutor=None):
    manejador = manejador or (lambda p: httpx.Response(200, content=b"%PDF-1.4 hola"))
    return descargar(url, max_bytes, 5, cliente(manejador), resolutor or (lambda h, p: PUBLICA))


def test_descarga_correcta_devuelve_contenido_y_nombre() -> None:
    contenido, nombre = bajar("https://ejemplo.com/recibos/factura%201.pdf")
    assert contenido.startswith(b"%PDF")
    assert nombre == "factura 1.pdf"


@pytest.mark.parametrize(
    "url",
    ["ftp://ejemplo.com/a.pdf", "file:///etc/passwd", "no es url", "https://", "https://[::1"],
)
def test_url_con_esquema_o_forma_invalida(url) -> None:
    with pytest.raises(ErrorServicio) as error:
        bajar(url)
    assert error.value.http == 422


def test_url_con_credenciales_se_rechaza() -> None:
    with pytest.raises(ErrorServicio) as error:
        bajar("https://usuario:clave@ejemplo.com/a.pdf")
    assert error.value.codigo == "url_invalida"


@pytest.mark.parametrize("puerto", [22, 8080, 6379])
def test_solo_puertos_80_y_443(puerto) -> None:
    with pytest.raises(ErrorServicio) as error:
        bajar(f"http://ejemplo.com:{puerto}/a.pdf")
    assert error.value.codigo == "url_no_permitida"


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.10",
        "169.254.169.254",
        "172.16.0.1",
        "::1",
        "fe80::1%eth0",
    ],
)
def test_direcciones_privadas_se_rechazan(ip) -> None:
    with pytest.raises(ErrorServicio) as error:
        bajar("https://ejemplo.com/a.pdf", resolutor=resolver_a(ip))
    assert error.value.codigo == "url_no_permitida"


def test_si_una_sola_de_las_direcciones_es_privada_se_rechaza() -> None:
    mixta = lambda h, p: PUBLICA + [(0, 0, 0, "", ("10.0.0.1", 0))]  # noqa: E731
    with pytest.raises(ErrorServicio):
        bajar("https://ejemplo.com/a.pdf", resolutor=mixta)


def test_una_redireccion_a_una_direccion_privada_se_rechaza() -> None:
    def manejador(peticion: httpx.Request) -> httpx.Response:
        if peticion.url.host == "ejemplo.com":
            return httpx.Response(302, headers={"location": "http://interno.local/secreto"})
        return httpx.Response(200, content=b"%PDF")

    def resolutor(host, puerto):
        return PUBLICA if host == "ejemplo.com" else [(0, 0, 0, "", ("10.0.0.9", 0))]

    with pytest.raises(ErrorServicio) as error:
        bajar("https://ejemplo.com/a.pdf", manejador, resolutor=resolutor)
    assert error.value.codigo == "url_no_permitida"


def test_redireccion_a_un_destino_publico_se_sigue() -> None:
    def manejador(peticion: httpx.Request) -> httpx.Response:
        if peticion.url.path == "/a.pdf":
            return httpx.Response(301, headers={"location": "/final.pdf"})
        return httpx.Response(200, content=b"%PDF-1.4 final")

    contenido, nombre = bajar("https://ejemplo.com/a.pdf", manejador)
    assert contenido.endswith(b"final")
    assert nombre == "final.pdf"


def test_demasiadas_redirecciones() -> None:
    def manejador(peticion: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/otra"})

    with pytest.raises(ErrorServicio) as error:
        bajar("https://ejemplo.com/a.pdf", manejador)
    assert error.value.codigo == "descarga_fallida"


def test_archivo_demasiado_grande_se_corta_sin_bajarlo_entero() -> None:
    manejador = lambda p: httpx.Response(200, content=b"0" * 5000)  # noqa: E731
    with pytest.raises(ErrorServicio) as error:
        bajar("https://ejemplo.com/a.pdf", manejador, max_bytes=1000)
    assert error.value.http == 413


def test_estado_distinto_de_200_es_502() -> None:
    with pytest.raises(ErrorServicio) as error:
        bajar("https://ejemplo.com/a.pdf", lambda p: httpx.Response(404))
    assert error.value.http == 502


def test_timeout_es_504() -> None:
    def manejador(peticion: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lento", request=peticion)

    with pytest.raises(ErrorServicio) as error:
        bajar("https://ejemplo.com/a.pdf", manejador)
    assert error.value.http == 504
