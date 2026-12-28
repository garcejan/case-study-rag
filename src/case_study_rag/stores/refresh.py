"""Keep the store data up to date without a restart."""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from case_study_rag.stores.export import PRAGUE, ExportError, parse_export, prague_now
from case_study_rag.stores.lookup import StoreIndex

log = logging.getLogger(__name__)

EXPORT_URL = "https://www.o2.cz/servis/prodejny-export/export.json"
REFRESH_HOUR = 3  # Czech time
RETRY = timedelta(minutes=5)
CHECK_SECONDS = 60.0


def download_export() -> bytes:
    response = httpx.get(EXPORT_URL, timeout=15)
    response.raise_for_status()
    return response.content


def next_refresh(now: datetime) -> datetime:
    """The next 3:00 in Czechia, also across a change to or from summer time."""
    at = now.astimezone(PRAGUE).replace(hour=REFRESH_HOUR, minute=0, second=0, microsecond=0)
    if at.astimezone(UTC) <= now.astimezone(UTC):
        at += timedelta(days=1)
    return at.astimezone(UTC)


class StoreData:
    """Holds the current data. Starts with the copy shipped with the app."""

    def __init__(
        self,
        fallback: Path,
        fetch: Callable[[], bytes] = download_export,
        now: Callable[[], datetime] = prague_now,
    ) -> None:
        self._fetch = fetch
        self._now = now
        self.tried = False  # becomes True after the first download, whether it worked or not
        self._current = StoreIndex(parse_export(fallback.read_bytes(), is_fallback=True))

    @property
    def current(self) -> StoreIndex:
        """Read this once per request, so that one answer uses one version of the data."""
        return self._current

    def refresh(self) -> bool:
        """Download and check the export. If anything fails, keep the last good copy."""
        try:
            new = parse_export(self._fetch(), self._now().date())
        except (httpx.HTTPError, ExportError) as error:
            kept = self._current.data.exported_at
            log.error("Refresh failed, keeping data from %s: %s", kept, error)
            return False
        # Data and search index change in one assignment, so readers never see half an update.
        self._current = StoreIndex(new)
        log.info("Loaded %d stores exported at %s", len(new.stores), new.exported_at)
        return True

    def run(self, stop: threading.Event) -> None:
        """Refresh now and then every day at 3:00 until `stop` is set. Retry after a failure.

        Checks the clock every minute instead of sleeping until 3:00, so that a computer
        waking from sleep catches up at once.
        """
        due = self._now().astimezone(UTC)
        while not stop.is_set():
            now = self._now().astimezone(UTC)
            if now >= due:
                due = next_refresh(now) if self._refresh_safely() else now + RETRY
            stop.wait(CHECK_SECONDS)

    def _refresh_safely(self) -> bool:
        try:
            return self.refresh()
        except Exception:  # a bug here must not end the refresh for good
            log.exception("Unexpected error during refresh")
            return False
        finally:
            self.tried = True
