"""The `stores` service: keeps the store data fresh and finds stores for a question."""

import os
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException

from case_study_rag.shared.api import (
    FindRequest,
    FindResponse,
    FoundStore,
    MapResponse,
    MapStore,
    this_pod,
)
from case_study_rag.shared.logs import log_requests, serve, set_up_logs
from case_study_rag.stores.cards import card_days, make_card
from case_study_rag.stores.days import days_in
from case_study_rag.stores.export import PRAGUE, prague_now
from case_study_rag.stores.lookup import label
from case_study_rag.stores.refresh import StoreData, download_export


def create_app() -> FastAPI:
    """Build the service from environment variables.

    SNAPSHOT: path of the saved export, used until the first download works.
    FIXED_DATE: for tests. Use the saved export as if today were this date, without O2.
    """
    set_up_logs("stores")
    snapshot = Path(os.environ["SNAPSHOT"])
    fetch: Callable[[], bytes] = download_export
    now: Callable[[], datetime] = prague_now
    if fixed := os.environ.get("FIXED_DATE"):
        noon = datetime.combine(datetime.fromisoformat(fixed), time(12), PRAGUE)
        fetch, now = snapshot.read_bytes, lambda: noon
    return build_app(StoreData(snapshot, fetch=fetch, now=now), now)


def main() -> None:
    serve(create_app())


def build_app(data: StoreData, now: Callable[[], datetime]) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        stop = threading.Event()
        threading.Thread(target=data.run, args=(stop,), name="refresh", daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="O2 stores", lifespan=lifespan)
    log_requests(app, trust_request_id=True)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> dict[str, str | bool | int]:
        """Ready after the first download attempt. If it failed, the saved copy is used."""
        if not data.tried:
            raise HTTPException(503, "first download still running")
        current = data.current.data
        return {
            "exported_at": current.exported_at.isoformat(),
            "is_fallback": current.is_fallback,
            "stores": len(current.stores),
        }

    @app.post("/find")
    def find(request: FindRequest) -> FindResponse:
        index = data.current
        today = now().date()
        asked = days_in(request.question, today)
        days = asked or [day for day in request.previous_days if day >= today] or [today]
        week = _week(today)
        return FindResponse(
            stores=[
                FoundStore(
                    card=make_card(match.store, days),
                    week=card_days(match.store, week),
                    city=match.store.city,
                    label=label(match.store),
                    score=match.score,
                    reason=match.reason,
                )
                for match in index.find(request.question, request.previous)
            ],
            towns=sorted(index.towns_in(request.question)),
            asked_days=asked,
            exported_at=index.data.exported_at,
            is_fallback=index.data.is_fallback,
            today=today,
            served_by=this_pod(),
        )

    @app.get("/stores.json")
    def all_stores() -> MapResponse:
        """Every store, for the map."""
        dataset = data.current.data
        week = _week(now().date())
        return MapResponse(
            stores=[
                MapStore(
                    card=make_card(store, week),
                    city=store.city,
                    latitude=store.latitude,
                    longitude=store.longitude,
                )
                for store in dataset.stores.values()
            ],
            exported_at=dataset.exported_at,
            is_fallback=dataset.is_fallback,
        )

    return app


def _week(today: date) -> list[date]:
    return [today + timedelta(days=n) for n in range(7)]
