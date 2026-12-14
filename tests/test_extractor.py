"""Pruebas del extractor de Anthropic con un transporte HTTP simulado: no llaman a la red."""

import json

import anthropic
import httpx2
import pytest

from app.extractor import (
    ErrorProveedor,
    ExtractorAnthropic,
    ExtractorFalso,
    ProveedorTimeout,
    SalidaInvalida,
)


def respuesta_del_modelo(contenido: list[dict]) -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "modelo-de-prueba",
        "content": contenido,
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "usage": {"input_tokens": 120, "output_tokens": 45},
    }


def extractor(manejador) -> ExtractorAnthropic:
    cliente = anthropic.Anthropic(
        api_key="llave-falsa",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(manejador)),
    )
    return ExtractorAnthropic(cliente, "modelo-de-prueba")


def test_pdf_se_envia_como_documento_sin_forzar_la_herramienta() -> None:
    enviado = {}

    def manejador(peticion: httpx2.Request) -> httpx2.Response:
        enviado.update(json.loads(peticion.content))
        herramienta = {
            "type": "tool_use",
            "id": "tu_1",
            "name": "registrar_recibo",
            "input": {"es_recibo": True, "proveedor": "Acme", "total": "10.00"},
        }
        return httpx2.Response(200, json=respuesta_del_modelo([herramienta]))

    resultado = extractor(manejador).extraer(b"%PDF-1.4 contenido", "application/pdf")

    assert resultado.datos["proveedor"] == "Acme"
    assert (resultado.modelo, resultado.tokens_entrada, resultado.tokens_salida) == (
        "modelo-de-prueba",
        120,
        45,
    )
    # Forzar la herramienta da un 400 en los modelos más recientes: no debe enviarse.
    assert "tool_choice" not in enviado
    assert enviado["tools"][0]["name"] == "registrar_recibo"
    assert "registrar_recibo" in enviado["messages"][0]["content"][1]["text"]
    bloque = enviado["messages"][0]["content"][0]
    assert bloque["type"] == "document"
    assert bloque["source"]["media_type"] == "application/pdf"


def test_imagen_se_envia_como_imagen() -> None:
    enviado = {}

    def manejador(peticion: httpx2.Request) -> httpx2.Response:
        enviado.update(json.loads(peticion.content))
        herramienta = {"type": "tool_use", "id": "t", "name": "registrar_recibo", "input": {}}
        return httpx2.Response(200, json=respuesta_del_modelo([herramienta]))

    extractor(manejador).extraer(b"\x89PNG....", "image/png")
    assert enviado["messages"][0]["content"][0]["type"] == "image"


def test_un_error_del_proveedor_se_traduce_a_502() -> None:
    def manejador(peticion: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, json={"type": "error", "error": {"type": "api_error"}})

    with pytest.raises(ErrorProveedor) as error:
        extractor(manejador).extraer(b"%PDF", "application/pdf")
    assert (error.value.http, error.value.codigo) == (502, "proveedor_error")


def test_un_timeout_se_traduce_a_504() -> None:
    def manejador(peticion: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("lento", request=peticion)

    with pytest.raises(ProveedorTimeout) as error:
        extractor(manejador).extraer(b"%PDF", "application/pdf")
    assert error.value.http == 504


def test_sin_la_herramienta_la_salida_es_invalida() -> None:
    def manejador(peticion: httpx2.Request) -> httpx2.Response:
        texto = {"type": "text", "text": "Aquí está el recibo: ..."}
        return httpx2.Response(200, json=respuesta_del_modelo([texto]))

    with pytest.raises(SalidaInvalida):
        extractor(manejador).extraer(b"%PDF", "application/pdf")


def test_el_extractor_falso_no_necesita_llave() -> None:
    resultado = ExtractorFalso().extraer(b"cualquier cosa", "application/pdf")
    assert resultado.datos["total"] == "1160.00"


def test_un_rechazo_del_modelo_es_una_salida_invalida() -> None:
    def manejador(peticion: httpx2.Request) -> httpx2.Response:
        cuerpo = respuesta_del_modelo([]) | {"stop_reason": "refusal"}
        return httpx2.Response(200, json=cuerpo)

    with pytest.raises(SalidaInvalida) as error:
        extractor(manejador).extraer(b"%PDF", "application/pdf")
    assert "rechazó" in str(error.value)
