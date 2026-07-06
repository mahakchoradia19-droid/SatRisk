from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

from app.config.settings import get_settings


class ScanCapacityError(RuntimeError):
    """Raised when no scan slot frees up within the caller's wait budget."""


class ScanGate:
    """Global cap on concurrent heavy raster scans.

    Every deep/live scan streams dozens of satellite windows through numpy and
    GDAL decompression buffers. Individually each is bounded, but N of them at
    once — inline API requests, background jobs, portfolio batches, and the
    monitoring scheduler all being independent entry points — is how the server
    OOMs. This semaphore is acquired at pipeline entry, so every path is capped
    by the same budget regardless of who triggered the scan.

    Inline requests should pass a short `wait_seconds` and translate
    ScanCapacityError into HTTP 429; background workers pass None and queue.
    """

    def __init__(self, max_concurrent: int | None = None):
        self._max = max_concurrent or get_settings().max_concurrent_heavy_scans
        self._semaphore = threading.BoundedSemaphore(self._max)
        self._active = 0
        self._lock = threading.Lock()

    @contextmanager
    def slot(self, wait_seconds: float | None = None) -> Iterator[None]:
        acquired = (
            self._semaphore.acquire(timeout=wait_seconds)
            if wait_seconds is not None
            else self._semaphore.acquire()
        )
        if not acquired:
            raise ScanCapacityError(
                f"All {self._max} scan slots are busy. Retry shortly, or submit with "
                '{"background": true} so the scan queues instead of waiting.'
            )
        with self._lock:
            self._active += 1
        try:
            yield
        finally:
            with self._lock:
                self._active -= 1
            self._semaphore.release()

    def status(self) -> dict[str, int]:
        with self._lock:
            return {"max_concurrent_heavy_scans": self._max, "active_scans": self._active}


scan_gate = ScanGate()
