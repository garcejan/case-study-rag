import json
import tomllib
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from case_study_rag.shared.api import FindRequest, FindResponse
from case_study_rag.stores import app as stores_service
from case_study_rag.stores.export import PRAGUE
from case_study_rag.stores.refresh import StoreData

SNAPSHOT = Path(__file__).parents[1] / "data" / "raw" / "export_2026-12-28.json"
TODAY = date(2026, 12, 28)


@pytest.fixture
def export() -> dict[str, Any]:
    """The saved export as a fresh copy that a test may change."""
    content: dict[str, Any] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return content


@pytest.fixture(scope="session")
def questions() -> dict[str, list[dict[str, Any]]]:
    path = Path(__file__).with_name("questions.toml")
    return tomllib.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def loaded_stores_app() -> FastAPI:
    """The stores service with the saved export loaded, as on 28 December 2026."""

    def now() -> datetime:
        return datetime(2026, 12, 28, 12, tzinfo=PRAGUE)

    data = StoreData(SNAPSHOT, fetch=SNAPSHOT.read_bytes, now=now)
    data.refresh()
    return stores_service.build_app(data, now)


@pytest.fixture(scope="session")
def find(loaded_stores_app: FastAPI) -> Callable[..., FindResponse]:
    client = TestClient(loaded_stores_app)

    def find(question: str, previous: list[str] | None = None) -> FindResponse:
        request = FindRequest(question=question, previous=previous or [])
        response = client.post("/find", json=request.model_dump(mode="json"))
        return FindResponse.model_validate(response.json())

    return find
