# SPDX-License-Identifier: AGPL-3.0-only

import logging
import os

import uvicorn
from pydantic import ValidationError

from .app import create_app
from .config import ServerSettings
from .log_output import QueuedLogHandler


def main() -> None:
    try:
        settings = ServerSettings.model_validate(os.environ)
    except ValidationError as exc:
        raise SystemExit(str(exc)) from None

    handler = QueuedLogHandler()
    try:
        logging.basicConfig(
            level=settings.log_level.upper(), handlers=[handler], force=True
        )
        uvicorn.run(
            create_app(),
            host=str(settings.host),
            port=settings.port,
            workers=1,
            lifespan="on",
            timeout_graceful_shutdown=30,
            proxy_headers=False,
            server_header=False,
            access_log=False,
            log_config=None,
            log_level=settings.log_level,
        )
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()


if __name__ == "__main__":
    main()
