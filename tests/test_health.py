"""Prueba del endpoint de salud."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_responde_ok() -> None:
    cliente = TestClient(create_app(Settings(extractor="fake")))
    respuesta = cliente.get("/health")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok"}
