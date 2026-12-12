# SPDX-License-Identifier: AGPL-3.0-only

import json
import logging
import os
import re
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from unittest.mock import patch

import pytest
import uvicorn

from bield import __main__ as entry


def test_live_server_logs_correlated_errors_without_private_input(
    pytestconfig: pytest.Config,
) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "tests.test_server"],
        cwd=pytestconfig.rootpath / "apps/server",
        env={
            **os.environ,
            "BIELD_HOST": "127.0.0.1",
            "BIELD_PORT": "8000",
            "BIELD_LOG_LEVEL": "info",
            "FASTAPI_OTEL_AUTO_CONFIGURE": "false",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "private-" not in result.stdout + result.stderr
    records = [json.loads(line) for line in result.stderr.splitlines()]
    (request,) = [record["request"] for record in records if "request" in record]
    assert request["id"] == result.stdout.strip()
    assert request["route"] == "/items/{item}"
    assert request["status"] == 500
    assert request["error"] == "RuntimeError"
    assert re.fullmatch(r"test_server\.py:[1-9]\d*", request["location"])


if __name__ == "__main__":
    # Exercise production logging in its own process, including Uvicorn's handlers.
    logging.basicConfig()  # A library may have already installed a root handler.
    app = entry.create_app()
    run = uvicorn.Server.run

    @app.get("/items/{item}")
    async def broken(item: str) -> None:
        raise RuntimeError(f"private-error: {item}")

    def run_once(server: uvicorn.Server) -> None:
        with socket.socket() as listener, ThreadPoolExecutor(1) as pool:
            # Keep the ephemeral port reserved between bind and server startup.
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            client = HTTPConnection(*listener.getsockname(), timeout=5)
            serving = pool.submit(run, server, sockets=[listener])
            try:
                with closing(client):
                    client.request(
                        "GET",
                        "/items/private-id?token=private-query",
                        headers={"Authorization": "Bearer private-header"},
                    )
                    response = client.getresponse()
                    assert response.status == 500
                    assert b"private-" not in response.read()
                    print(response.getheader("X-Request-ID"))
            finally:
                server.should_exit = True
            serving.result()

    with (
        patch.object(entry, "create_app", return_value=app),
        patch.object(uvicorn.Server, "run", run_once),
    ):
        entry.main()
