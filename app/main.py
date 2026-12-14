"""Aplicación FastAPI: arma las piezas y registra las rutas."""

from fastapi import FastAPI

from app.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Crea la aplicación. Recibir `settings` permite probarla sin tocar el entorno."""
    app = FastAPI(title="Extractor de recibos")
    app.state.settings = settings or Settings()

    @app.get("/health")
    def health() -> dict[str, str]:
        """Indica que el proceso responde."""
        return {"estado": "ok"}

    return app


app = create_app()
