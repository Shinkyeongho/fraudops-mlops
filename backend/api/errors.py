"""Answers for errors that the packages below raise."""

import logging
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from backend.db.operations import AlertMissing
from backend.db.payments import TransactionConflict, TransactionMissing

LOGGER = logging.getLogger(__name__)


def install_error_handlers(app):
    @app.exception_handler(TransactionMissing)
    async def missing(_, __):
        return JSONResponse(status_code=404, content={"detail": "Transaction or challenge not found"})

    @app.exception_handler(TransactionConflict)
    async def conflict(_, error):
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(AlertMissing)
    async def missing_alert(_, __):
        return JSONResponse(status_code=404, content={"detail": "Alert not found"})

    @app.exception_handler(SQLAlchemyError)
    async def database_failure(request: Request, error):
        request_id = getattr(request.state, "request_id", uuid4().hex)
        LOGGER.error("database_failed request_id=%s error_type=%s", request_id, type(error).__name__)
        return JSONResponse(status_code=503, content={"detail": "Database unavailable", "request_id": request_id})
