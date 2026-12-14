"""Pruebas del repositorio SQLite."""

from decimal import Decimal

import pytest

from app.models import Concepto, Hallazgo, Recibo
from app.storage import Extraccion, ExtraccionRepetida, Repositorio


@pytest.fixture
def repo(tmp_path) -> Repositorio:
    return Repositorio(str(tmp_path / "datos" / "pruebas.db"))


def extraccion(id_: str, estado="ok", creado_en="2026-12-14T10:00:00+00:00", **extra) -> Extraccion:
    extra.setdefault("sha256", f"sha-{id_}")
    return Extraccion(id=id_, creado_en=creado_en, estado=estado, **extra)


def test_guardar_y_obtener_conserva_el_recibo_con_sus_decimales(repo) -> None:
    recibo = Recibo(
        proveedor="Acme",
        total=Decimal("1160.00"),
        conceptos=[Concepto(descripcion="A", importe=Decimal("1160.00"))],
    )
    hallazgo = Hallazgo(codigo="X", nivel="aviso", campo="total", mensaje="m")
    repo.guardar(extraccion("1", recibo=recibo, hallazgos=[hallazgo], archivo="a.pdf"))
    leida = repo.obtener("1")
    assert leida is not None
    assert leida.recibo == recibo
    assert leida.recibo.total == Decimal("1160.00")
    assert leida.hallazgos == [hallazgo]
    assert leida.archivo == "a.pdf"


def test_guardar_un_error_sin_recibo(repo) -> None:
    repo.guardar(extraccion("e", estado="error", error={"codigo": "c", "mensaje": "m"}))
    leida = repo.obtener("e")
    assert leida.recibo is None
    assert leida.error == {"codigo": "c", "mensaje": "m"}


def test_obtener_inexistente_devuelve_none(repo) -> None:
    assert repo.obtener("no-existe") is None


def test_listar_ordena_filtra_y_pagina(repo) -> None:
    repo.guardar(extraccion("a", "ok", "2026-12-14T10:00:00+00:00"))
    repo.guardar(extraccion("b", "revisar", "2026-12-14T11:00:00+00:00"))
    repo.guardar(extraccion("c", "ok", "2026-12-14T12:00:00+00:00"))
    todas, total = repo.listar()
    assert [e.id for e in todas] == ["c", "b", "a"]
    assert total == 3
    solo_ok, total_ok = repo.listar(estado="ok")
    assert [e.id for e in solo_ok] == ["c", "a"]
    assert total_ok == 2
    pagina, total_pagina = repo.listar(limit=1, offset=1)
    assert [e.id for e in pagina] == ["b"]
    assert total_pagina == 3


def test_los_datos_sobreviven_a_reabrir_la_base(tmp_path) -> None:
    ruta = str(tmp_path / "x.db")
    Repositorio(ruta).guardar(extraccion("1"))
    assert Repositorio(ruta).obtener("1") is not None


def test_buscar_por_sha256_ignora_los_errores_y_devuelve_el_mas_reciente(repo) -> None:
    repo.guardar(extraccion("viejo", "ok", "2026-12-14T10:00:00+00:00", sha256="abc"))
    repo.guardar(
        extraccion("nuevo", "revisar", "2026-12-14T11:00:00+00:00", sha256="abc"), reproceso=True
    )
    repo.guardar(extraccion("fallo", "error", "2026-12-14T12:00:00+00:00", sha256="abc"))
    assert repo.buscar_por_sha256("abc").id == "nuevo"
    assert repo.buscar_por_sha256("otro") is None


def test_dos_extracciones_vigentes_del_mismo_archivo_no_caben(repo) -> None:
    repo.guardar(extraccion("a", sha256="abc"))
    with pytest.raises(ExtraccionRepetida):
        repo.guardar(extraccion("b", sha256="abc"))
    assert repo.listar()[1] == 1


def test_el_indice_unico_no_estorba_a_errores_ni_a_reprocesos(repo) -> None:
    repo.guardar(extraccion("error-1", "error", sha256="abc"))
    repo.guardar(extraccion("error-2", "error", sha256="abc"))
    repo.guardar(extraccion("vigente", "ok", sha256="abc"))
    repo.guardar(extraccion("reproceso", "ok", sha256="abc"), reproceso=True)
    assert repo.listar()[1] == 4
