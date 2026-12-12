# SPDX-License-Identifier: AGPL-3.0-only

import json
import logging
import os
from collections.abc import Callable
from queue import Full, Queue, ShutDown
from threading import Lock, Thread

from .observability import ServerFormatter


def _write_stderr(line: str) -> None:
    # A blocked buffered write can hold stderr's lock during interpreter shutdown.
    remaining = memoryview(line.encode("utf-8"))
    while remaining:
        written = os.write(2, remaining)
        if not written:
            raise OSError("No progress writing to stderr")
        remaining = remaining[written:]


class QueuedLogHandler(logging.Handler):
    """Keep slow stream writes off the event loop, with bounded memory per process."""

    def __init__(
        self, write: Callable[[str], None] = _write_stderr, *, capacity: int = 1024
    ) -> None:
        super().__init__()
        self.setFormatter(ServerFormatter())
        self._write = write
        self._lines = Queue[str](maxsize=capacity)
        self._drop_lock = Lock()
        self._dropped = 0
        self._closing = False
        self._writer = Thread(target=self._drain, name="bield-log-writer", daemon=True)
        self._writer.start()

    def emit(self, record: logging.LogRecord) -> None:
        # Only sanitised JSON crosses the queue. Tracebacks can retain request data.
        try:
            self._lines.put_nowait(self.format(record))
        except Full, ShutDown, TypeError, ValueError:
            # Never fall back to writing the original record to stderr.
            with self._drop_lock:
                self._dropped += 1

    def _drain(self) -> None:
        while True:
            try:
                line = self._lines.get()
            except ShutDown:
                return

            with self._drop_lock:
                count, self._dropped = self._dropped, 0
            if count:
                warning = json.dumps({"level": "WARNING", "dropped": count})
                line = f"{warning}\n{line}"
            try:
                self._write(line + "\n")
            except OSError, ValueError:
                # Report lost events once the stream recovers.
                with self._drop_lock:
                    self._dropped += count + 1
            finally:
                self._lines.task_done()

    def close(self) -> None:
        # logging.shutdown() may close the handler again during interpreter exit.
        if self._closing:
            return
        self._closing = True
        self._lines.shutdown()
        # Give queued events time to drain even if the queue was full at shutdown.
        self._writer.join(timeout=2)
        super().close()
