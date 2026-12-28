"""Keep the store data up to date without a restart."""

import logging
import threading
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx

from case_study_rag.lookup import StoreIndex
from case_study_rag.stores import ExportError, parse_export, prague_today

log = logging.getLogger(__name__)

EXPORT_URL = "https://www.o2.cz/servis/prodejny-export/export.json"
REFRESH_SECONDS = 3600.0
RETRY_SECONDS = 300.0


def download_export() -> bytes:
    response = httpx.get(EXPORT_URL, timeout=15)
    response.raise_for_status()
    return response.content


class StoreData:
    """Holds the current data. Starts with the copy shipped with the app."""

    def __init__(
        self,
        fallback: Path,
        fetch: Callable[[], bytes] = download_export,
        today: Callable[[], date] = prague_today,
    ) -> None:
        self._fetch = fetch
        self._today = today
        self._current = StoreIndex(parse_export(fallback.read_bytes(), is_fallback=True))

    @property
    def current(self) -> StoreIndex:
        """Read this once per request, so that one answer uses one version of the data."""
        return self._current

    def refresh(self) -> bool:
        """Download and check the export. If anything fails, keep the last good copy."""
        try:
            new = parse_export(self._fetch(), self._today())
        except (httpx.HTTPError, ExportError) as error:
            kept = self._current.data.exported_at
            log.error("Refresh failed, keeping data from %s: %s", kept, error)
            return False
        # Data and search index change in one assignment, so readers never see half an update.
        self._current = StoreIndex(new)
        log.info("Loaded %d stores exported at %s", len(new.stores), new.exported_at)
        return True

    def run(self, stop: threading.Event) -> None:
        """Refresh now and then every hour, or sooner after a failure, until `stop` is set."""
        while not stop.is_set():
            try:
                ok = self.refresh()
            except Exception:  # a bug here must not end the refresh for good
                log.exception("Unexpected error during refresh")
                ok = False
            stop.wait(REFRESH_SECONDS if ok else RETRY_SECONDS)
