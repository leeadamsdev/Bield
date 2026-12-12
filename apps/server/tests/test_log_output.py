# SPDX-License-Identifier: AGPL-3.0-only

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Event

from bield.log_output import QueuedLogHandler


def test_slow_output_does_not_block_requests_and_overflow_is_reported() -> None:
    output = StringIO()
    started = Event()
    resume = Event()

    def write(text: str) -> None:
        started.set()
        if not resume.wait(timeout=5):
            raise TimeoutError("Log output was never released")
        output.write(text)

    handler = QueuedLogHandler(write, capacity=1)

    def log(request_id: str) -> None:
        record = logging.LogRecord(
            "bield.http", logging.INFO, __file__, 1, {"id": request_id}, (), None
        )
        handler.handle(record)

    with ThreadPoolExecutor(1) as pool:
        try:
            first = pool.submit(log, "first")
            assert started.wait(timeout=2)
            first.result(timeout=1)
            pool.submit(log, "queued").result(timeout=1)
            pool.submit(log, "overflow").result(timeout=1)
        finally:
            resume.set()
            handler.close()

    records = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [r["request"]["id"] for r in records if "request" in r] == [
        "first",
        "queued",
    ]
    assert sum(r.get("dropped", 0) for r in records) == 1


def test_failed_writes_are_counted_and_output_resumes() -> None:
    output = StringIO()
    attempts = 0

    def write(text: str) -> None:
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise BrokenPipeError
        output.write(text)

    handler = QueuedLogHandler(write)
    try:
        for message in ("first", "second", "recovered"):
            handler.handle(
                logging.LogRecord("bield", logging.INFO, __file__, 1, message, (), None)
            )
    finally:
        handler.close()

    warning, recovered = [json.loads(line) for line in output.getvalue().splitlines()]
    assert warning == {"level": "WARNING", "dropped": 2}
    assert recovered["message"] == "recovered"
