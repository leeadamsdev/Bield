# SPDX-License-Identifier: AGPL-3.0-only

import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from bield.config import ServerSettings


def test_default_bind_address_is_local() -> None:
    local = ServerSettings.model_validate({})
    assert str(local.host) == "127.0.0.1"
    assert local.port == 8000


def test_environment_overrides_bind_address() -> None:
    configured = ServerSettings.model_validate(
        {"BIELD_HOST": "::1", "BIELD_PORT": "9001"}
    )
    assert str(configured.host) == "::1"
    assert configured.port == 9001


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("BIELD_HOST", ""),
        ("BIELD_HOST", "https://example.invalid"),
        ("BIELD_PORT", "0"),
        ("BIELD_PORT", "65536"),
        ("BIELD_PORT", "invalid"),
        ("BIELD_LOG_LEVEL", "trace"),
    ],
)
def test_rejects_invalid_server_settings(key: str, value: str) -> None:
    with pytest.raises(ValidationError):
        ServerSettings.model_validate({key: value})


def test_invalid_configuration_fails_at_startup_without_echoing_values(
    pytestconfig: pytest.Config,
) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "bield"],
        cwd=pytestconfig.rootpath / "apps/server",
        env={**os.environ, "BIELD_PORT": "private-value"},
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode != 0
    assert "BIELD_PORT" in result.stderr
    assert "private-value" not in result.stderr
    assert "Traceback" not in result.stderr
