"""Errores del servicio con su código HTTP y un formato de respuesta único."""

from app.storage import Extraccion


class ErrorServicio(Exception):
    """Una petición que no se pudo atender. Viaja al cliente como `{"error": {...}}`."""

    def __init__(self, http: int, codigo: str, mensaje: str, extraccion_id: str | None = None):
        """`extraccion_id` solo existe si el fallo ya quedó guardado como extracción `error`."""
        super().__init__(mensaje)
        self.http = http
        self.codigo = codigo
        self.mensaje = mensaje
        self.extraccion_id = extraccion_id

    def cuerpo(self) -> dict[str, dict[str, str]]:
        """El JSON de la respuesta de error."""
        error = {"codigo": self.codigo, "mensaje": self.mensaje}
        if self.extraccion_id:
            error["extraccion_id"] = self.extraccion_id
        return {"error": error}


class ExtraccionFallida(ErrorServicio):
    """El documento se procesó y falló: queda guardado con estado `error`."""

    def __init__(self, http: int, extraccion: Extraccion):
        """Toma código y mensaje de la propia extracción."""
        assert extraccion.error is not None
        error = extraccion.error
        super().__init__(http, error["codigo"], error["mensaje"], extraccion.id)
