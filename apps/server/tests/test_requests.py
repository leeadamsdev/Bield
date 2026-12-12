# SPDX-License-Identifier: AGPL-3.0-only

import json
import logging
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from bield.app import create_app
from bield.observability import ServerFormatter


def test_issues_fresh_request_ids_even_when_a_client_supplies_one() -> None:
    supplied = UUID("ecf8a78b-dbc9-44a4-bc0b-c3c69d763bc6")
    with TestClient(create_app(), headers={"X-Request-ID": str(supplied)}) as client:
        first = client.get("/health/live")
        second = client.get("/missing")

    first_id = UUID(first.headers["x-request-id"])
    second_id = UUID(second.headers["x-request-id"])
    assert len({supplied, first_id, second_id}) == 3


def test_request_log_uses_route_template_and_omits_private_input(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app()

    @app.get("/items/{item}")
    async def item_detail(item: str) -> str:
        return item

    with caplog.at_level(logging.INFO, logger="bield"), TestClient(app) as client:
        response = client.get(
            "/items/private-id?token=private-value",
            headers={"Authorization": "Bearer private-header"},
        )
        client.get("/private-unmatched")

    assert response.status_code == 200
    formatter = ServerFormatter()
    logs = [formatter.format(r) for r in caplog.records if r.name == "bield.http"]
    assert "private-" not in "".join(logs)
    matched, unmatched = [json.loads(line)["request"] for line in logs]
    assert matched["route"] == "/items/{item}"
    assert matched["id"] == response.headers["x-request-id"]
    assert matched["status"] == 200
    assert unmatched["route"] is None
    assert unmatched["status"] == 404


def test_server_errors_are_correlated_without_exposing_exception_details(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app()

    @app.get("/broken")
    async def broken() -> None:
        raise RuntimeError("private-error")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/broken")

    assert response.status_code == 500
    (record,) = [r for r in caplog.records if r.name == "bield.http"]
    request = json.loads(ServerFormatter().format(record))["request"]
    assert request["id"] == response.headers["x-request-id"]
    assert request["status"] == 500
    assert request["error"] == "RuntimeError"
    filename, line = request["location"].split(":")
    assert filename == "test_requests.py"
    assert int(line) > 0
    assert "private-error" not in response.text
    assert "private-error" not in caplog.text


def test_server_tracebacks_keep_the_failure_location_without_exception_text() -> None:
    try:
        raise ValueError("private-exception-text")
    except ValueError as exc:
        record = logging.LogRecord(
            "uvicorn.error",
            logging.ERROR,
            __file__,
            1,
            "Exception in ASGI application",
            (),
            (type(exc), exc, exc.__traceback__),
        )
    output = ServerFormatter().format(record)
    assert "ValueError" in output
    assert "test_requests.py" in output
    assert "private-exception-text" not in output


def test_plain_text_lifespan_tracebacks_are_redacted() -> None:
    record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "Traceback (most recent call last):\nRuntimeError: private-config\n",
        (),
        None,
    )
    output = ServerFormatter().format(record)
    assert json.loads(output)["level"] == "ERROR"
    assert "private-config" not in output
