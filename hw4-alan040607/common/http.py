from fastapi import FastAPI
from fastapi_swagger import patch_fastapi

from common.db import health


def create_app(prefix: str, title: str, description: str) -> FastAPI:
    app = FastAPI(
        title=title,
        description=description,
        docs_url=None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        openapi_url=f"{prefix}/openapi.json",
    )
    # Шлюз направляет документы и все их ресурсы в тот же сервис, что и API.
    patch_fastapi(
        app,
        docs_url=f"{prefix}/docs",
        swagger_js_url=f"{prefix}/docs/swagger-ui-bundle.js",
        swagger_css_url=f"{prefix}/docs/swagger-ui.css",
        swagger_favicon_url=f"{prefix}/docs/favicon.png",
        swagger_ui_parameters={"validatorUrl": None},
    )
    app.get("/health", include_in_schema=False)(health)
    app.get(f"{prefix}/health", include_in_schema=False)(health)
    return app
