# SPDX-License-Identifier: AGPL-3.0-only

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from types import TracebackType
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("bield.http")


def _location(tb: TracebackType) -> str:
    while tb.tb_next:
        tb = tb.tb_next
    return f"{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}"


class ServerFormatter(logging.Formatter):
    """Format logs emitted by the API and ASGI server."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "pid": record.process,
            "logger": record.name,
        }
        if record.exc_info and record.exc_info[0]:
            # Exception messages and source lines can contain private input.
            entry["error"] = record.exc_info[0].__name__
            if tb := record.exc_info[2]:
                entry["location"] = _location(tb)
        elif record.name == logger.name:
            entry["request"] = record.msg
        else:
            message = record.getMessage()
            # Starlette sends lifespan tracebacks to Uvicorn as plain text.
            if record.name == "uvicorn.error" and "\n" in message:
                message = "Multiline server diagnostic redacted"
            entry["message"] = message
        return json.dumps(entry)


class RequestLogMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        started = perf_counter()
        status = 500
        failure: dict[str, str] = {}

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception as exc:
            failure["error"] = type(exc).__name__
            if tb := exc.__traceback__:
                failure["location"] = _location(tb)
            raise
        finally:
            # A raw path can identify a user, even when routing failed.
            route = getattr(scope.get("route"), "path", None)
            logger.log(
                logging.ERROR if failure or status >= 500 else logging.INFO,
                {
                    "id": request_id,
                    "route": route,
                    "status": status,
                    "duration_ms": round((perf_counter() - started) * 1000, 2),
                    **failure,
                },
            )
