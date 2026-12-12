# SPDX-License-Identifier: AGPL-3.0-only

from ipaddress import IPv4Address, IPv6Address
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ServerSettings(BaseModel):
    """Process settings read when starting the server."""

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    host: IPv4Address | IPv6Address = Field(
        default=IPv4Address("127.0.0.1"), validation_alias="BIELD_HOST"
    )
    port: int = Field(default=8000, ge=1, le=65535, validation_alias="BIELD_PORT")
    log_level: Literal["debug", "info", "warning", "error"] = Field(
        default="info", validation_alias="BIELD_LOG_LEVEL"
    )
