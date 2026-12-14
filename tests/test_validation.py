"""Pruebas de la normalización y de las reglas de validación."""

from datetime import date
from decimal import Decimal

import pytest

from app.models import Concepto, Recibo, clave_factura, normalizar_importe, recibo_desde_dict
from app.validation import calcular_estado, validar

HOY = date(2026, 12, 14)


def recibo_valido(**cambios) -> Recibo:
    datos = {
        "proveedor": "Papelería López",
        "folio": "A-123",
        "fecha": "2026-12-09",
        "moneda": "MXN",
        "subtotal": Decimal("1000.00"),
        "impuestos": Decimal("160.00"),
        "total": Decimal("1160.00"),
        "conceptos": [
            Concepto(
                descripcion="Resma",
                cantidad=Decimal("2"),
                precio_unitario=Decimal("250.00"),
                importe=Decimal("500.00"),
            ),
            Concepto(descripcion="Toner", importe=Decimal("500.00")),
        ],
    }
    datos.update(cambios)
    return Recibo(**datos)


def codigos(recibo: Recibo) -> set[str]:
    return {h.codigo for h in validar(recibo, HOY)}


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("1160", Decimal("1160.00")),
        ("$1,160.50", Decimal("1160.50")),
        ("1.160,50", Decimal("1160.50")),
        (12.345, Decimal("12.35")),
        (7, Decimal("7.00")),
        (None, None),
        ("  ", None),
    ],
)
def test_normalizar_importe(entrada, esperado) -> None:
    assert normalizar_importe(entrada) == esperado


@pytest.mark.parametrize("entrada", ["abc", "NaN", "Infinity", True])
def test_normalizar_importe_rechaza_lo_no_numerico(entrada) -> None:
    with pytest.raises(ValueError):
        normalizar_importe(entrada)


def test_la_cantidad_no_se_redondea_a_centavos() -> None:
    recibo, _ = recibo_desde_dict({"conceptos": [{"cantidad": "1.125", "importe": "10"}]})
    assert recibo.conceptos[0].cantidad == Decimal("1.125")


def test_recibo_valido_no_tiene_hallazgos() -> None:
    assert validar(recibo_valido(), HOY) == []
    assert calcular_estado([]) == "ok"


def test_total_distinto_de_la_suma_se_marca() -> None:
    assert "TOTAL_NO_CUADRA" in codigos(recibo_valido(total=Decimal("1200.00")))


def test_total_sin_subtotal_se_compara_con_la_suma_de_conceptos() -> None:
    recibo = recibo_valido(subtotal=None, impuestos=None, total=Decimal("1000.00"))
    assert validar(recibo, HOY) == []
    assert "TOTAL_NO_CUADRA" in codigos(recibo_valido(subtotal=None, total=Decimal("900.00")))


def test_subtotal_distinto_de_la_suma_se_marca() -> None:
    assert "SUMA_NO_CUADRA" in codigos(recibo_valido(subtotal=Decimal("900.00")))


def test_la_tolerancia_es_de_un_centavo() -> None:
    assert validar(recibo_valido(total=Decimal("1160.01")), HOY) == []
    assert "TOTAL_NO_CUADRA" in codigos(recibo_valido(total=Decimal("1160.02")))


@pytest.mark.parametrize("campo", ["proveedor", "folio", "fecha", "total"])
def test_campo_obligatorio_faltante(campo) -> None:
    hallazgos = validar(recibo_valido(**{campo: None}), HOY)
    assert any(h.codigo == "CAMPO_FALTANTE" and h.campo == campo for h in hallazgos)


def test_sin_conceptos_es_critico() -> None:
    assert "CAMPO_FALTANTE" in codigos(recibo_valido(conceptos=[]))


def test_fecha_invalida_ambigua_y_futura() -> None:
    assert "FECHA_INVALIDA" in codigos(recibo_valido(fecha="ayer"))
    assert "FECHA_AMBIGUA" in codigos(recibo_valido(fecha="03/04/2026"))
    assert "FECHA_FUTURA" in codigos(recibo_valido(fecha="2027-01-01"))


def test_total_no_positivo() -> None:
    recibo = recibo_valido(
        subtotal=None, impuestos=None, total=Decimal("0.00"), conceptos=[Concepto(importe=0)]
    )
    assert "TOTAL_NO_POSITIVO" in codigos(recibo)


def test_concepto_sin_importe_y_concepto_que_no_cuadra() -> None:
    sin_importe = recibo_valido(conceptos=[Concepto(descripcion="X")])
    assert "CONCEPTO_INCOMPLETO" in codigos(sin_importe)
    mal = Concepto(cantidad=Decimal("3"), precio_unitario=Decimal("10"), importe=Decimal("25"))
    assert "CONCEPTO_NO_CUADRA" in codigos(recibo_valido(conceptos=[mal]))


def test_la_moneda_es_opcional() -> None:
    assert validar(recibo_valido(moneda=None), HOY) == []


@pytest.mark.parametrize(
    ("entrada", "esperada"),
    [("mxn", "MXN"), ("USD", "USD"), ("$", None), ("pesos", None), ("", None), (None, None)],
)
def test_la_moneda_solo_conserva_codigos_iso(entrada, esperada) -> None:
    recibo, hallazgos = recibo_desde_dict({"moneda": entrada})
    assert recibo.moneda == esperada
    assert hallazgos == []


def test_cualquier_hallazgo_manda_a_revisar() -> None:
    hallazgos = validar(recibo_valido(total=Decimal("1.00")), HOY)
    assert calcular_estado(hallazgos) == "revisar"


def test_recibo_desde_dict_normaliza_y_no_pierde_importes_raros() -> None:
    recibo, hallazgos = recibo_desde_dict(
        {
            "proveedor": "  Acme ",
            "moneda": "mxn",
            "total": "$1,160.00",
            "subtotal": "mucho",
            "conceptos": [{"descripcion": "A", "importe": "10"}, "basura"],
        }
    )
    assert recibo.proveedor == "Acme"
    assert recibo.moneda == "MXN"
    assert recibo.total == Decimal("1160.00")
    assert recibo.subtotal is None
    assert len(recibo.conceptos) == 1
    assert [h.codigo for h in hallazgos] == ["IMPORTE_INVALIDO"]
    assert hallazgos[0].campo == "subtotal"


@pytest.mark.parametrize(
    ("texto", "esperada"),
    [
        ("2026-12-09", date(2026, 12, 9)),
        ("9 dic 2026", date(2026, 12, 9)),
        ("9 de diciembre de 2026", date(2026, 12, 9)),
        ("09/12/2026", None),
        ("25/12/2026", date(2026, 12, 25)),
        ("12/25/2026", date(2026, 12, 25)),
        ("05/05/2026", date(2026, 5, 5)),
    ],
)
def test_interpretar_fecha(texto, esperada) -> None:
    from app.fechas import FechaAmbigua, interpretar_fecha

    if esperada is None:
        with pytest.raises(FechaAmbigua):
            interpretar_fecha(texto)
    else:
        assert interpretar_fecha(texto) == esperada


@pytest.mark.parametrize("texto", ["ayer", "31/02/2026", "9 foo 2026", "13/13/2026", "2026-13-01"])
def test_interpretar_fecha_rechaza_lo_no_reconocible(texto) -> None:
    from app.fechas import interpretar_fecha

    with pytest.raises(ValueError):
        interpretar_fecha(texto)


def test_recibo_desde_dict_normaliza_la_fecha_y_conserva_la_dudosa() -> None:
    assert recibo_desde_dict({"fecha": "9 dic 2026"})[0].fecha == "2026-12-09"
    assert recibo_desde_dict({"fecha": "03/04/2026"})[0].fecha == "03/04/2026"


@pytest.mark.parametrize(
    ("proveedor", "folio", "esperada"),
    [
        ("Papelería López", "A-123", "papelerialopez|a123"),
        ("PAPELERIA  LOPEZ", " a 123 ", "papelerialopez|a123"),
        ("Acme", "000123", "acme|123"),
        ("Acme", None, None),
        (None, "123", None),
        ("Acme", "000", None),
        ("---", "123", None),
    ],
)
def test_clave_factura(proveedor, folio, esperada) -> None:
    assert clave_factura(Recibo(proveedor=proveedor, folio=folio)) == esperada
