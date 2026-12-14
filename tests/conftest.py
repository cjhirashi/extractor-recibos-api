"""Piezas compartidas por las pruebas de la API."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.extractor import ExtractorFalso
from app.main import create_app
from app.storage import Repositorio

PDF = b"%PDF-1.4\n% documento de prueba\n"


@pytest.fixture
def repositorio(tmp_path) -> Repositorio:
    return Repositorio(str(tmp_path / "pruebas.db"))


@pytest.fixture
def crear_cliente(repositorio):
    """Devuelve una función que arma un cliente con el extractor que se le indique."""

    def crear(extractor=None, **ajustes) -> TestClient:
        settings = Settings(extractor="fake", **ajustes)
        return TestClient(create_app(settings, extractor or ExtractorFalso(), repositorio))

    return crear


@pytest.fixture
def cliente(crear_cliente) -> TestClient:
    return crear_cliente()
