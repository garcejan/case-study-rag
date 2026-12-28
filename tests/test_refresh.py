import json
import threading
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from conftest import SNAPSHOT, TODAY

from case_study_rag import refresh
from case_study_rag.refresh import StoreData


def store_data(fetch: Callable[[], bytes]) -> StoreData:
    return StoreData(SNAPSHOT, fetch=fetch, today=lambda: TODAY)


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


def test_run_repeats_after_failures_and_unexpected_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(refresh, "RETRY_SECONDS", 0.0)
    stop = threading.Event()
    calls = 0

    def fetch() -> bytes:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("bug")
        if calls == 2:
            return unavailable()
        stop.set()
        return SNAPSHOT.read_bytes()

    data = store_data(fetch)
    thread = threading.Thread(target=data.run, args=(stop,))
    thread.start()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert calls == 3 and not data.current.data.is_fallback
