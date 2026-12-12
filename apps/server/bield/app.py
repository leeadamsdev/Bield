# SPDX-License-Identifier: AGPL-3.0-only

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .observability import RequestLogMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    app.state.ready = True
    try:
        yield
    finally:
        app.state.ready = False


def create_app() -> FastAPI:
    app = FastAPI(title="Bield", lifespan=lifespan, openapi_url=None)
    app.state.ready = False
    app.add_middleware(RequestLogMiddleware)

    # FastAPI sends unhandled errors outside the application middleware stack.
    @app.exception_handler(Exception)
    async def server_error(request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            {"detail": "Internal server error"},
            status_code=500,
            headers={"X-Request-ID": request.state.request_id},
        )

    @app.get("/health/live", include_in_schema=False)
    async def liveness() -> JSONResponse:
        return JSONResponse({"status": "alive"}, headers={"Cache-Control": "no-store"})

    @app.get("/health/ready", include_in_schema=False)
    async def readiness() -> JSONResponse:
        ready = app.state.ready
        return JSONResponse(
            {"status": "ready" if ready else "not_ready"},
            status_code=200 if ready else 503,
            headers={"Cache-Control": "no-store"},
        )

    return app
