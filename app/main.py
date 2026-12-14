"""Aplicación FastAPI: arma las piezas y registra las rutas."""

from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import Settings
from app.errors import ErrorServicio
from app.extractor import Extractor, crear_extractor
from app.fetcher import descargar
from app.service import extraccion_previa, procesar
from app.storage import Repositorio


def create_app(
    settings: Settings | None = None,
    extractor: Extractor | None = None,
    repositorio: Repositorio | None = None,
) -> FastAPI:
    """Crea la aplicación. Recibir las piezas permite probarla sin red ni disco compartido."""
    settings = settings or Settings()
    extractor = extractor or crear_extractor(settings)
    repositorio = repositorio or Repositorio(settings.database_path)
    app = FastAPI(title="Extractor de recibos")

    @app.exception_handler(ErrorServicio)
    async def _error_servicio(_: Request, error: ErrorServicio) -> JSONResponse:
        return JSONResponse(error.cuerpo(), status_code=error.http)

    @app.exception_handler(RequestValidationError)
    async def _peticion_invalida(_: Request, error: RequestValidationError) -> JSONResponse:
        detalle = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
        return JSONResponse(
            {"error": {"codigo": "peticion_invalida", "mensaje": detalle}}, status_code=422
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        """Indica que el proceso responde."""
        return {"estado": "ok"}

    @app.post("/extract", status_code=201)
    def extract(
        response: Response,
        file: Annotated[UploadFile | None, File()] = None,
        url: Annotated[str | None, Form()] = None,
        reprocesar: bool = False,
    ) -> dict:
        """Extrae los datos de un recibo o factura (PDF o imagen, por archivo o URL).

        Si el mismo archivo ya se procesó, devuelve esa extracción con 200 y sin llamar al modelo;
        `reprocesar=true` fuerza una nueva.
        """
        if (file is None) == (url is None):
            raise ErrorServicio(
                422, "entrada_invalida", "Envía exactamente uno: el campo `file` o el campo `url`."
            )
        limite = settings.max_upload_mb * 1024 * 1024
        if file is not None:
            contenido, nombre = file.file.read(limite + 1), file.filename
        else:
            contenido, nombre = descargar(url, limite, settings.fetch_timeout_s)
        if len(contenido) > limite:
            raise ErrorServicio(
                413, "archivo_demasiado_grande", f"El máximo es {settings.max_upload_mb} MB."
            )
        previa = None if reprocesar else extraccion_previa(contenido, repositorio)
        if previa is not None:
            response.status_code = 200
            return previa.model_dump(mode="json")
        return procesar(contenido, nombre, extractor, repositorio).model_dump(mode="json")

    @app.get("/extractions")
    def listar(
        estado: Literal["ok", "revisar", "error"] | None = None,
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ) -> dict:
        """Lista lo procesado, de lo más reciente a lo más antiguo, con su estado."""
        items, total = repositorio.listar(estado, limit, offset)
        return {
            "items": [i.model_dump(mode="json") for i in items],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @app.get("/extractions/{extraccion_id}")
    def detalle(extraccion_id: str) -> dict:
        """Devuelve una extracción."""
        extraccion = repositorio.obtener(extraccion_id)
        if extraccion is None:
            raise ErrorServicio(404, "no_encontrada", "No existe esa extracción.")
        return extraccion.model_dump(mode="json")

    return app
