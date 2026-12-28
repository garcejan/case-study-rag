import json
from datetime import date, time
from typing import Any

import pytest
from conftest import SNAPSHOT, TODAY

from case_study_rag.stores.export import Dataset, DayHours, ExportError, Hours, parse_export


@pytest.fixture(scope="module")
def data() -> Dataset:
    return parse_export(SNAPSHOT.read_bytes(), TODAY)


def parse(export: dict[str, Any], today: date = TODAY) -> Dataset:
    return parse_export(json.dumps(export).encode(), today)


def test_loads_every_store(data: Dataset) -> None:
    assert len(data.stores) == 139


def test_cleans_contacts(data: Dataset) -> None:
    store = data.stores["666"]
    assert store.phone == "+420 220 513 272"
    assert store.email is not None and "cestlice" in store.email.lower()


def test_store_without_a_phone(data: Dataset) -> None:
    without = [store.name for store in data.stores.values() if store.phone is None]
    assert len(without) == 1 and "Novo Plaza" in without[0]


def test_unescapes_names(data: Dataset) -> None:
    assert "Breda & Weinstein" in data.stores["850"].name


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 30), DayHours(Hours(time(9), time(21)), "dated")),
        (date(2026, 12, 31), DayHours(Hours(time(9), time(15)), "dated")),  # New Year's Eve
        (date(2027, 1, 7), DayHours(Hours(time(9), time(21)), "regular")),  # after the 7 days
    ],
)
def test_hours_by_date(data: Dataset, day: date, expected: DayHours) -> None:
    assert data.stores["666"].hours_on(day) == expected


def test_closed_on_a_holiday_but_open_on_that_weekday_later(data: Dataset) -> None:
    store = data.stores["656"]  # Kladno
    assert store.hours_on(date(2027, 1, 1)) == DayHours(None, "dated")
    assert store.hours_on(date(2027, 1, 8)) == DayHours(Hours(time(8), time(20)), "regular")


def test_old_copy_gives_only_regular_hours() -> None:
    old = parse_export(SNAPSHOT.read_bytes(), is_fallback=True)
    assert old.is_fallback
    assert old.stores["666"].hours_on(date(2026, 12, 31)).source == "regular"


@pytest.mark.parametrize("content", [b"", b"<html>Maintenance</html>", b"[]", b"{}", b"\xff\xfe"])
def test_refuses_a_file_that_is_not_an_export(content: bytes) -> None:
    with pytest.raises(ExportError, match="not a store export"):
        parse_export(content, TODAY)


def test_refuses_too_few_stores(export: dict[str, Any]) -> None:
    export["premises"] = export["premises"][:99]
    with pytest.raises(ExportError, match="only 99 stores"):
        parse(export)


def test_refuses_hours_that_do_not_include_today(export: dict[str, Any]) -> None:
    with pytest.raises(ExportError, match="139 of 139 .* no hours for 2027-01-04"):
        parse(export, today=date(2027, 1, 4))


@pytest.mark.parametrize(
    "change",
    [
        {"address": None},
        {"openingHoursOriginal": []},
        {"id": "656"},  # already used by another store
        {
            "openingHoursRaw": [
                {"date": "2026-12-28", "from": "20:00", "to": "8:00", "status": "Otevřeno"}
            ]
        },
    ],
)
def test_skips_one_broken_store(export: dict[str, Any], change: dict[str, Any]) -> None:
    export["premises"][5].update(change)
    assert len(parse(export).stores) == 138


def test_refuses_many_broken_stores(export: dict[str, Any]) -> None:
    for store in export["premises"][:7]:
        del store["name"]
    with pytest.raises(ExportError, match="7 of 139 stores are broken"):
        parse(export)
