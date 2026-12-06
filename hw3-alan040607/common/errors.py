"""Only infrastructure helpers are shared; services own their business data."""
import logging
import sqlite3

from fastapi.responses import JSONResponse


def install_storage_handlers(app):
    async def unavailable(request, error):
        logging.getLogger("uvicorn.error").error("Local storage failure: %s", type(error).__name__)
        return JSONResponse(status_code=503, content={
            "detail": "Локальное хранилище временно недоступно. Результат операции может быть неизвестен."
        })

    app.add_exception_handler(sqlite3.Error, unavailable)
    app.add_exception_handler(OSError, unavailable)
