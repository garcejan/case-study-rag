"""Both services together, in memory. Only the network between them is left out."""

import json
import logging
import threading
import time
from collections.abc import Iterator
from datetime import datetime

import httpx
import pytest
from conftest import SNAPSHOT
from fastapi import FastAPI
from fastapi.testclient import TestClient

from case_study_rag.answering.assistant import MAX_CARDS
from case_study_rag.shared.logs import JsonFormatter
from case_study_rag.stores import app as stores_service
from case_study_rag.stores.export import PRAGUE
from case_study_rag.stores.refresh import StoreData
from case_study_rag.web import app as web


def wait_until_ready(client: TestClient) -> None:
    deadline = time.monotonic() + 5
    while client.get("/readyz").status_code != 200:
        assert time.monotonic() < deadline, "not ready in time"
        time.sleep(0.01)


@pytest.fixture
def stores_app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("SNAPSHOT", str(SNAPSHOT))
    monkeypatch.setenv("FIXED_DATE", "2026-12-28")
    return stores_service.create_app()


@pytest.fixture
def client(stores_app: FastAPI) -> Iterator[TestClient]:
    app = web.build_app("http://stores", transport=httpx.ASGITransport(app=stores_app))
    with TestClient(stores_app) as stores, TestClient(app) as client:
        wait_until_ready(stores)
        yield client


def test_assignment_question_returns_the_store_card(client: TestClient) -> None:
    answer = client.post(
        "/ask", json={"question": "jaké je telefonní číslo pro čestlickou pobočku O2?"}
    ).json()
    assert answer["cards"][0]["id"] == "666"
    assert answer["cards"][0]["phone"] == "+420 220 513 272"
    assert answer["is_fallback"] is False


def test_card_has_the_hours_of_the_day_asked_about(client: TestClient) -> None:
    question = "Do kolika je na Silvestra otevřeno v Čestlicích?"
    [day] = client.post("/ask", json={"question": question}).json()["cards"][0]["days"]
    assert (day["date"], day["closes"]) == ("2026-12-31", "15:00:00")


def test_question_about_praha_shows_a_few_of_its_stores(client: TestClient) -> None:
    answer = client.post("/ask", json={"question": "Jaké prodejny máte v Praze?"}).json()
    assert 0 < len(answer["cards"]) <= MAX_CARDS
    assert answer["map_link"] == "/map?q=Praha"


@pytest.mark.parametrize(
    ("question", "ids"),
    [
        ("Jakou otevírací dobu má O2 v Globusu v Pardubicích?", ["760"]),
        ("O2 na Černém Mostě, kdy zavírají?", ["766"]),
        ("seznam poboček Plzeň", ["674", "676", "762", "780"]),
        ("Kdy máte otevřeno?", []),
    ],
)
def test_chooses_the_right_cards(client: TestClient, question: str, ids: list[str]) -> None:
    answer = client.post("/ask", json={"question": question}).json()
    assert [card["id"] for card in answer["cards"]] == ids


@pytest.mark.parametrize("question", ["", "x" * 501])
def test_refuses_empty_and_very_long_questions(client: TestClient, question: str) -> None:
    assert client.post("/ask", json={"question": question}).status_code == 422


def test_explains_when_stores_is_down() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    app = web.build_app("http://stores", transport=httpx.MockTransport(refuse))
    response = TestClient(app).post("/ask", json={"question": "Klatovy"})
    assert response.status_code == 503
    assert "try again" in response.json()["detail"]
    assert TestClient(app).get("/readyz").status_code == 200


def test_ready_only_after_the_first_download_attempt() -> None:
    let_go = threading.Event()

    def slow_and_broken() -> bytes:
        let_go.wait(5)
        raise httpx.ConnectError("O2 is down")

    def now() -> datetime:
        return datetime(2026, 12, 28, 12, tzinfo=PRAGUE)

    app = stores_service.build_app(StoreData(SNAPSHOT, fetch=slow_and_broken, now=now), now)
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503
        let_go.set()
        wait_until_ready(client)
        assert client.get("/readyz").json()["is_fallback"] is True


def test_request_id_links_both_services_and_the_question_is_not_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    lines: list[dict[str, object]] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(json.loads(JsonFormatter("test").format(record)))

    handler = Collect()
    logging.getLogger("case_study_rag").addHandler(handler)
    try:
        response = client.post(
            "/ask", json={"question": "Klatovy"}, headers={"X-Request-ID": "chosen-by-caller"}
        )
    finally:
        logging.getLogger("case_study_rag").removeHandler(handler)
    requests = {line["path"]: line["request_id"] for line in lines if line["message"] == "request"}
    assert requests["/ask"] == requests["/find"] == response.headers["X-Request-ID"]
    assert requests["/ask"] != "chosen-by-caller"
    assert "Klatovy" not in json.dumps(lines)
