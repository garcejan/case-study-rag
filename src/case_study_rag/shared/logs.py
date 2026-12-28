"""Structured logs: one JSON object per line, with the request ID that links both services."""

import json
import logging
import os
import time
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

import uvicorn
from fastapi import FastAPI, Request, Response

REQUEST_ID = "X-Request-ID"
QUIET_PATHS = {"/healthz", "/readyz"}
request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

log = logging.getLogger(__name__)


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self._service = service

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "service": self._service,
            "request_id": request_id.get(),
            "message": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def set_up_logs(service: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter(service))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def serve(app: FastAPI) -> None:
    """Run until stopped. Uvicorn's own messages go through the JSON logs too."""
    uvicorn.run(
        app,
        host="0.0.0.0",  # noqa: S104 - reached through the container's network
        port=int(os.environ.get("PORT", "8000")),
        access_log=False,
        log_config=None,
        timeout_graceful_shutdown=10,
    )


def log_requests(app: FastAPI, *, trust_request_id: bool) -> None:
    """Log each request. Never logs the question, which may contain personal data."""

    @app.middleware("http")
    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        given = request.headers.get(REQUEST_ID) if trust_request_id else None
        token = request_id.set(given or uuid.uuid4().hex)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            if request.url.path not in QUIET_PATHS:
                fields = {
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                }
                log.info("request", extra={"fields": fields})
            response.headers[REQUEST_ID] = request_id.get() or ""
            return response
        finally:
            request_id.reset(token)
