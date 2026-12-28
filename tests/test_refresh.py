import json
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from conftest import SNAPSHOT

from case_study_rag.stores import refresh
from case_study_rag.stores.export import PRAGUE
from case_study_rag.stores.refresh import StoreData, next_refresh

NOW = datetime(2026, 12, 28, 13, tzinfo=PRAGUE)


def store_data(fetch: Callable[[], bytes]) -> StoreData:
    return StoreData(SNAPSHOT, fetch=fetch, now=lambda: NOW)


def test_starts_with_the_shipped_copy_and_replaces_it() -> None:
    data = store_data(SNAPSHOT.read_bytes)
    assert data.current.data.is_fallback
    assert data.refresh()
    assert not data.current.data.is_fallback


def test_new_export_replaces_the_old_one(export: dict[str, Any]) -> None:
    data = store_data(lambda: json.dumps(export).encode())
    data.refresh()
    export["premises"][0]["name"] = "Moved store"
    data.refresh()
    assert data.current.data.stores["656"].name == "Moved store"


def unavailable() -> bytes:
    raise httpx.ConnectError("O2 is down")


@pytest.mark.parametrize("fetch", [unavailable, lambda: b"<html>Maintenance</html>"])
def test_failed_refresh_keeps_the_last_good_copy(
    fetch: Callable[[], bytes], caplog: pytest.LogCaptureFixture
) -> None:
    responses = iter([SNAPSHOT.read_bytes, fetch])
    data = store_data(lambda: next(responses)())
    assert data.refresh()
    good = data.current
    assert not data.refresh()
    assert data.current is good
    assert "keeping data from" in caplog.text


def test_download_refuses_an_error_page(monkeypatch: pytest.MonkeyPatch) -> None:
    def error_page(url: str, timeout: float) -> httpx.Response:
        return httpx.Response(503, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", error_page)
    assert not StoreData(SNAPSHOT).refresh()


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-28T13:00+01:00", "2026-12-29T03:00+01:00"),
        ("2026-12-28T02:59+01:00", "2026-12-28T03:00+01:00"),
        ("2026-12-28T03:00+01:00", "2026-12-29T03:00+01:00"),
        ("2026-12-28T23:30+00:00", "2026-12-29T03:00+01:00"),  # already the 29th in Czechia
        ("2027-03-27T12:00+01:00", "2027-03-28T03:00+02:00"),  # summer time starts
        ("2027-10-30T12:00+02:00", "2027-10-31T03:00+01:00"),  # summer time ends
    ],
)
def test_next_refresh_is_at_three_in_czechia(now: str, expected: str) -> None:
    assert next_refresh(datetime.fromisoformat(now)) == datetime.fromisoformat(expected)


def test_run_refreshes_at_start_retries_and_then_waits_for_three(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A clock that moves one minute per check replaces the real one."""
    monkeypatch.setattr(refresh, "CHECK_SECONDS", 0.0)
    clock = NOW
    refreshed_at: list[str] = []
    stop = threading.Event()

    def now() -> datetime:
        return clock

    def fetch() -> bytes:
        refreshed_at.append(f"{clock:%d. %H:%M}")
        if len(refreshed_at) == 1:
            raise RuntimeError("bug")
        if len(refreshed_at) == 2:
            return unavailable()
        return SNAPSHOT.read_bytes()

    def wait(timeout: float | None = None) -> bool:
        nonlocal clock
        clock += timedelta(minutes=1)
        if len(refreshed_at) == 5:
            stop.set()
        return stop.is_set()

    monkeypatch.setattr(stop, "wait", wait)
    data = StoreData(SNAPSHOT, fetch=fetch, now=now)
    data.run(stop)
    assert refreshed_at == ["28. 13:00", "28. 13:05", "28. 13:10", "29. 03:00", "30. 03:00"]
    assert not data.current.data.is_fallback
