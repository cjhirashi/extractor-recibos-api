"""Prueba del endpoint de salud."""


def test_health_responde_ok(cliente) -> None:
    respuesta = cliente.get("/health")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok"}
