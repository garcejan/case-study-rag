from datetime import date, time

import pytest
from conftest import SNAPSHOT, TODAY

from case_study_rag.stores.cards import make_card
from case_study_rag.stores.export import Dataset, parse_export


@pytest.fixture(scope="module")
def data() -> Dataset:
    return parse_export(SNAPSHOT.read_bytes(), TODAY)


def test_card_shows_the_record(data: Dataset) -> None:
    card = make_card(data.stores["666"], [date(2026, 12, 31), date(2027, 1, 7)])
    assert card.name == "OC Hypermarket Albert"
    assert card.address == "Obchodní 111, Praha"
    assert card.phone == "+420 220 513 272"
    assert card.map_link == "/map?store=666"
    assert [(d.opens, d.closes, d.source) for d in card.days] == [
        (time(9), time(15), "dated"),
        (time(9), time(21), "regular"),
    ]


def test_closed_day_has_no_times(data: Dataset) -> None:
    [day] = make_card(data.stores["656"], [date(2027, 1, 1)]).days
    assert day.opens is None and day.closes is None


def test_every_store_makes_a_card(data: Dataset) -> None:
    for store in data.stores.values():
        card = make_card(store, [TODAY])
        assert card.name and card.address not in card.name


def test_store_named_only_by_its_address(data: Dataset) -> None:
    assert make_card(data.stores["672"], [TODAY]).name == "O2 Karlovy Vary"
