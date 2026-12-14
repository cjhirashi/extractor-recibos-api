"""Pruebas de los endpoints con extractores simulados: no llaman a la red."""

from app.extractor import (
    ErrorProveedor,
    ExtractorFalso,
    ProveedorTimeout,
    Resultado,
    SalidaInvalida,
)
from tests.conftest import PDF


class ExtractorQueDevuelve:
    """Extractor de prueba que devuelve los datos de un recibo con los cambios indicados."""

    def __init__(self, **cambios) -> None:
        self.cambios = cambios
        self.llamadas = 0

    def extraer(self, contenido: bytes, tipo: str) -> Resultado:
        self.llamadas += 1
        datos = ExtractorFalso().extraer(contenido, tipo).datos | self.cambios
        return Resultado(datos=datos, modelo="prueba", tokens_entrada=10, tokens_salida=5)


class ExtractorQueFalla:
    def __init__(self, error: ErrorProveedor) -> None:
        self.error = error

    def extraer(self, contenido: bytes, tipo: str) -> Resultado:
        raise self.error


def subir(cliente, contenido=PDF, nombre="recibo.pdf"):
    return cliente.post("/extract", files={"file": (nombre, contenido)})


def test_recibo_correcto_sale_ok_y_se_guarda(cliente) -> None:
    respuesta = subir(cliente)
    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "ok"
    assert cuerpo["hallazgos"] == []
    assert cuerpo["recibo"]["total"] == "1160.00"
    assert cuerpo["recibo"]["proveedor"] == "Papelería López"
    assert cuerpo["archivo"] == "recibo.pdf"
    assert cliente.get(f"/extractions/{cuerpo['id']}").json() == cuerpo


def test_total_inconsistente_sale_revisar_y_no_se_da_por_bueno(crear_cliente) -> None:
    cliente = crear_cliente(ExtractorQueDevuelve(total="1200.00"))
    cuerpo = subir(cliente).json()
    assert cuerpo["estado"] == "revisar"
    assert [h["codigo"] for h in cuerpo["hallazgos"]] == ["TOTAL_NO_CUADRA"]


def test_dato_incompleto_sale_revisar(crear_cliente) -> None:
    cliente = crear_cliente(ExtractorQueDevuelve(folio=None))
    cuerpo = subir(cliente).json()
    assert cuerpo["estado"] == "revisar"
    assert cuerpo["hallazgos"][0]["campo"] == "folio"


def test_documento_que_no_es_recibo_es_error_422_y_queda_guardado(crear_cliente) -> None:
    cliente = crear_cliente(ExtractorQueDevuelve(es_recibo=False))
    respuesta = subir(cliente)
    assert respuesta.status_code == 422
    error = respuesta.json()["error"]
    assert error["codigo"] == "documento_no_reconocido"
    guardada = cliente.get(f"/extractions/{error['extraccion_id']}").json()
    assert guardada["estado"] == "error"


def test_timeout_del_proveedor_es_504_y_queda_guardado(crear_cliente) -> None:
    cliente = crear_cliente(ExtractorQueFalla(ProveedorTimeout("lento")))
    respuesta = subir(cliente)
    assert respuesta.status_code == 504
    assert respuesta.json()["error"]["codigo"] == "proveedor_timeout"
    assert cliente.get("/extractions", params={"estado": "error"}).json()["total"] == 1


def test_proveedor_caido_y_salida_invalida_son_502(crear_cliente) -> None:
    for error in (ErrorProveedor("caído"), SalidaInvalida("basura")):
        respuesta = subir(crear_cliente(ExtractorQueFalla(error)))
        assert respuesta.status_code == 502


def test_tipo_no_admitido_es_415_y_no_se_guarda(cliente) -> None:
    respuesta = subir(cliente, b"MZ no soy un pdf", "malware.pdf")
    assert respuesta.status_code == 415
    assert cliente.get("/extractions").json()["total"] == 0


def test_archivo_demasiado_grande_es_413(crear_cliente) -> None:
    cliente = crear_cliente(max_upload_mb=1)
    respuesta = subir(cliente, PDF + b"0" * (1024 * 1024))
    assert respuesta.status_code == 413


def test_sin_documento_es_422(cliente) -> None:
    respuesta = cliente.post("/extract")
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "entrada_invalida"


def test_listado_filtra_por_estado_y_pagina(crear_cliente) -> None:
    ok = crear_cliente(ExtractorQueDevuelve(folio="F-1"))
    subir(ok, PDF + b"a")
    subir(crear_cliente(ExtractorQueDevuelve(folio="F-2")), PDF + b"b")
    subir(crear_cliente(ExtractorQueDevuelve(total="1.00", folio="Z-9")), PDF + b"c")
    todos = ok.get("/extractions").json()
    assert todos["total"] == 3
    assert {i["estado"] for i in todos["items"]} == {"ok", "revisar"}
    assert ok.get("/extractions", params={"estado": "revisar"}).json()["total"] == 1
    pagina = ok.get("/extractions", params={"limit": 1, "offset": 2}).json()
    assert len(pagina["items"]) == 1


def test_parametros_invalidos_usan_el_formato_unico_de_error(cliente) -> None:
    for parametros in ({"estado": "otro"}, {"limit": 0}, {"limit": 101}, {"offset": -1}):
        respuesta = cliente.get("/extractions", params=parametros)
        assert respuesta.status_code == 422
        assert respuesta.json()["error"]["codigo"] == "peticion_invalida"


def test_extraccion_inexistente_es_404(cliente) -> None:
    respuesta = cliente.get("/extractions/no-existe")
    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrada"


def test_archivo_y_url_a_la_vez_es_422(cliente) -> None:
    respuesta = cliente.post(
        "/extract", files={"file": ("a.pdf", PDF)}, data={"url": "https://ejemplo.com/a.pdf"}
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "entrada_invalida"


def test_url_a_una_direccion_interna_es_422_y_no_se_guarda(cliente) -> None:
    respuesta = cliente.post("/extract", data={"url": "http://127.0.0.1/a.pdf"})
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "url_no_permitida"
    assert cliente.get("/extractions").json()["total"] == 0


def test_el_mismo_archivo_devuelve_la_extraccion_existente_sin_llamar_al_modelo(
    crear_cliente,
) -> None:
    extractor = ExtractorQueDevuelve()
    cliente = crear_cliente(extractor)
    primera = subir(cliente)
    segunda = subir(cliente, nombre="otro-nombre.pdf")
    assert (primera.status_code, segunda.status_code) == (201, 200)
    assert segunda.json() == primera.json()
    assert extractor.llamadas == 1
    assert cliente.get("/extractions").json()["total"] == 1


def test_reprocesar_fuerza_una_extraccion_nueva(crear_cliente) -> None:
    extractor = ExtractorQueDevuelve()
    cliente = crear_cliente(extractor)
    primera = subir(cliente).json()
    segunda = cliente.post("/extract?reprocesar=true", files={"file": ("a.pdf", PDF)})
    assert segunda.status_code == 201
    assert segunda.json()["id"] != primera["id"]
    assert extractor.llamadas == 2


def test_un_archivo_que_fallo_se_vuelve_a_procesar(crear_cliente, repositorio) -> None:
    fallido = crear_cliente(ExtractorQueFalla(ProveedorTimeout("lento")))
    assert subir(fallido).status_code == 504
    reintento = subir(crear_cliente(ExtractorQueDevuelve()))
    assert reintento.status_code == 201
    assert reintento.json()["estado"] == "ok"


def test_el_mismo_archivo_por_url_tambien_se_reconoce(crear_cliente, monkeypatch) -> None:
    import app.main as principal

    monkeypatch.setattr(principal, "descargar", lambda url, limite, plazo: (PDF, "a.pdf"))
    extractor = ExtractorQueDevuelve()
    cliente = crear_cliente(extractor)
    subir(cliente)
    respuesta = cliente.post("/extract", data={"url": "https://ejemplo.com/a.pdf"})
    assert respuesta.status_code == 200
    assert extractor.llamadas == 1


def test_mismo_proveedor_y_folio_en_otro_archivo_se_marca_como_duplicado(crear_cliente) -> None:
    cliente = crear_cliente()
    original = subir(cliente, PDF + b"1").json()
    copia = subir(cliente, PDF + b"2").json()
    assert original["estado"] == "ok"
    assert copia["estado"] == "revisar"
    hallazgo = copia["hallazgos"][0]
    assert hallazgo["codigo"] == "FOLIO_DUPLICADO"
    assert original["id"] in hallazgo["mensaje"]
    assert cliente.get("/extractions", params={"estado": "revisar"}).json()["total"] == 1


def test_el_duplicado_ignora_mayusculas_acentos_y_ceros_a_la_izquierda(crear_cliente) -> None:
    cliente = crear_cliente(ExtractorQueDevuelve(proveedor="PAPELERIA LOPEZ", folio="a-123"))
    subir(cliente, PDF + b"1")
    otro = crear_cliente(ExtractorQueDevuelve(proveedor="Papelería López", folio="00A123"))
    assert subir(otro, PDF + b"2").json()["hallazgos"][0]["codigo"] == "FOLIO_DUPLICADO"


def test_mismo_folio_de_otro_proveedor_no_es_duplicado(crear_cliente) -> None:
    subir(crear_cliente(), PDF + b"1")
    otro = crear_cliente(ExtractorQueDevuelve(proveedor="Ferretería Pérez"))
    cuerpo = subir(otro, PDF + b"2").json()
    assert cuerpo["estado"] == "ok"
    assert cuerpo["hallazgos"] == []


def test_mismo_monto_con_folio_distinto_son_facturas_distintas(crear_cliente) -> None:
    subir(crear_cliente(), PDF + b"1")
    otra = crear_cliente(ExtractorQueDevuelve(folio="A-124"))
    assert subir(otra, PDF + b"2").json()["estado"] == "ok"


def test_una_extraccion_fallida_no_cuenta_como_original(crear_cliente) -> None:
    subir(crear_cliente(ExtractorQueDevuelve(es_recibo=False)), PDF + b"1")
    assert subir(crear_cliente(), PDF + b"2").json()["estado"] == "ok"
