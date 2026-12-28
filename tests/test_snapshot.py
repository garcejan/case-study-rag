"""The saved export is the fixed input for all other tests, so check it first."""

import json
from pathlib import Path
from typing import Any

import pytest

SNAPSHOT = Path(__file__).parents[1] / "data" / "raw" / "export_2026-12-28.json"
WEEK = [
    "2026-12-28",
    "2026-12-29",
    "2026-12-30",
    "2026-12-31",
    "2027-01-01",
    "2027-01-02",
    "2027-01-03",
]


@pytest.fixture(scope="module")
def stores() -> list[dict[str, Any]]:
    premises: list[dict[str, Any]] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["premises"]
    return premises


def test_has_139_stores_with_unique_ids(stores: list[dict[str, Any]]) -> None:
    assert len(stores) == 139
    assert len({store["id"] for store in stores}) == 139


def test_every_store_has_hours_for_the_same_week(stores: list[dict[str, Any]]) -> None:
    for store in stores:
        assert [day["date"] for day in store["openingHoursRaw"]] == WEEK, store["name"]


def test_cestlice_closes_early_on_new_years_eve(stores: list[dict[str, Any]]) -> None:
    cestlice = next(store for store in stores if store["id"] == "666")
    hours = {day["date"]: (day["from"], day["to"]) for day in cestlice["openingHoursRaw"]}
    assert hours["2026-12-31"] == ("9:00", "15:00")
