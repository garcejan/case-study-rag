import tomllib
from pathlib import Path
from typing import Any

import pytest
from conftest import SNAPSHOT, TODAY

from case_study_rag.shared.text import fold
from case_study_rag.stores.export import parse_export
from case_study_rag.stores.lookup import StoreIndex

QUESTIONS: dict[str, list[dict[str, Any]]] = tomllib.loads(
    Path(__file__).with_name("questions.toml").read_text(encoding="utf-8")
)
PASS_MARK = 0.95


@pytest.fixture(scope="module")
def index() -> StoreIndex:
    return StoreIndex(parse_export(SNAPSHOT.read_bytes(), TODAY))


def found(index: StoreIndex, question: str, previous: tuple[str, ...] = ()) -> set[str]:
    return {match.store.id for match in index.find(question, previous)}


def test_question_set_reaches_the_pass_mark(index: StoreIndex) -> None:
    """The quality gate: every wanted store must be among those sent to the model."""
    questions = QUESTIONS["question"]
    missed = [
        q["text"]
        for q in questions
        if not set(q["stores"]) <= found(index, q["text"], tuple(q.get("previous", ())))
    ]
    score = 1 - len(missed) / len(questions)
    assert score >= PASS_MARK, f"{score:.0%} of {len(questions)} questions, missed: {missed}"


def test_question_set_only_names_real_stores(index: StoreIndex) -> None:
    for q in QUESTIONS["question"]:
        assert {*q["stores"], *q.get("previous", ())} <= index.data.stores.keys(), q["text"]


def test_sends_few_stores_unless_the_question_is_about_praha(index: StoreIndex) -> None:
    """Sending every store would also pass the gate, so check that the lookup is selective."""
    sizes = sorted(len(found(index, q["text"])) for q in QUESTIONS["question"])
    assert sizes[len(sizes) // 2] <= 6
    assert sizes[-1] <= 26  # 21 in Praha and 5 from the text search


@pytest.mark.parametrize("question", [q["text"] for q in QUESTIONS["no_store"]])
def test_no_town_match_without_a_store_there(index: StoreIndex, question: str) -> None:
    assert index.towns_in(question) == set()


def test_every_town_is_found_by_name(index: StoreIndex) -> None:
    cities = {store.city for store in index.data.stores.values()}
    assert len(cities) == 92
    for city in cities:
        assert index.towns_in(f"O2 {city}") == {city}
        assert index.towns_in(f"o2 {fold(city)}") == {city}


@pytest.mark.parametrize(
    ("question", "city"),
    [
        ("v Klatovech", "Klatovy"),
        ("klatovská pobočka", "Klatovy"),
        ("v Písku", "Písek"),
        ("v Liberci", "Liberec"),
        ("liberecká prodejna", "Liberec"),
        ("v Plzni", "Plzeň"),
        ("plzeňské prodejny", "Plzeň"),
        ("v Praze", "Praha"),
        ("pražské pobočky", "Praha"),
        ("in Prague", "Praha"),
        ("in Pilsen", "Plzeň"),
        ("v Havlíčkově Brodě", "Havlíčkův Brod"),
        ("v Uherském Brodě", "Uherský Brod"),
        ("v Kutné Hoře", "Kutná Hora"),
        ("v Hradci Králové", "Hradec Králové"),
        ("v Jindřichově Hradci", "Jindřichův Hradec"),
        ("v Karlových Varech", "Karlovy Vary"),
        ("v Mariánských Lázních", "Mariánské Lázně"),
        ("v Českých Budějovicích", "České Budějovice"),
        ("v Českém Krumlově", "Český Krumlov"),
        ("ve Frýdku-Místku", "Frýdek - Místek"),
        ("ve Žďáru nad Sázavou", "Žďár nad Sázavou"),
        ("v Rožnově pod Radhoštěm", "Rožnov pod Radhoštěm"),
        ("v Rychnově nad Kněžnou", "Rychnov nad Kněžnou"),
        ("v Novém Jičíně", "Nový Jičín"),
        ("v Jičíně", "Jičín"),
        ("ve Strakonicích", "Strakonice I."),
        ("v Třebíči", "Třebíč"),
        ("v Dejvicích", "Praha"),
        ("na Vinohradech", "Praha"),
    ],
)
def test_town_in_other_forms(index: StoreIndex, question: str, city: str) -> None:
    assert index.towns_in(question) == {city}


def test_named_town_wins_over_a_praha_district(index: StoreIndex) -> None:
    assert index.towns_in("Žižkova ulice v Havlíčkově Brodě") == {"Havlíčkův Brod"}


def test_follow_up_keeps_the_previous_store(index: StoreIndex) -> None:
    reasons = {m.store.id: m.reason for m in index.find("A v sobotu?", ["858"])}
    assert reasons["858"] == "previous"


def test_ignores_a_previous_store_that_no_longer_exists(index: StoreIndex) -> None:
    assert "0" not in found(index, "A v sobotu?", ("0",))


@pytest.mark.parametrize("question", ["", "???", "你好"])
def test_odd_questions_do_not_fail(index: StoreIndex, question: str) -> None:
    index.find(question)
