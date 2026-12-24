from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.errors import register_handlers
from app.core.logging import configure
from app.core.settings import get_settings


def create_app() -> FastAPI:
    configure(get_settings().log_level)
    settings = get_settings()
    app = FastAPI(
        title="DataFlow",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["*"],
    )
    register_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
