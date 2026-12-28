from collections.abc import Callable

import pytest

from case_study_rag.answering.check import parse_answer, problems
from case_study_rag.shared.api import FindResponse

Find = Callable[..., FindResponse]
NEW_YEARS_EVE = "Do kolika je na Silvestra otevřeno v Čestlicích?"  # 9:00-15:00
NORMAL_DAY = "Kdy mají ve středu otevřeno v Čestlicích?"  # 9:00-21:00
ANY_DAY = "Kontakt na prodejnu v Čestlicích"
HOLIDAY = "Je na Nový rok otevřeno na Kladně, Italská 50?"  # closed


def check(found: FindResponse, answer: str) -> list[str]:
    return problems(parse_answer(answer, found.stores), found.stores, found.asked_days)


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        (ANY_DAY, "Telefon je +420 220 513 272. PRODEJNY: 666"),
        (ANY_DAY, "Call 220-513-272 or write to cestlice@o2.cz.\nPRODEJNY: 666"),
        (ANY_DAY, "Obchodní 111, Praha, tel. 220513272.\nPRODEJNY: 666"),
        (ANY_DAY, "Otevřeno 9:00-21:00, 31. 12. 2026 jen 9:00–15:00.\nPRODEJNY: 666"),
        (NORMAL_DAY, "Ve středu 30.12. od 9 do 21 hodin.\nPRODEJNY: 666"),
        (NORMAL_DAY, "Open from 9 AM to 9 PM.\nPRODEJNY: 666"),
        (NORMAL_DAY, "Open 9.00-21.00.\nPRODEJNY: 666"),
        (NORMAL_DAY, "Otevřeno 09:00 až 21:00.\nPRODEJNY: 666"),
        (NEW_YEARS_EVE, "Zavírají v 15:00.\nPRODEJNY: 666"),
        (NEW_YEARS_EVE, "It closes at 3 p.m.\nPRODEJNY: 666"),
        (NEW_YEARS_EVE, "It closes at 3:00 PM on 31 December.\nPRODEJNY: 666"),
        (HOLIDAY, "Na Nový rok je zavřeno.\nPRODEJNY: 656"),
        (ANY_DAY, "V Praze je 21 prodejen.\nPRODEJNY: žádná"),
    ],
)
def test_accepts_correct_answers(find: Find, question: str, answer: str) -> None:
    assert check(find(question), answer) == []


@pytest.mark.parametrize(
    ("question", "answer", "problem"),
    [
        (ANY_DAY, "Telefon je +420 220 513 999.\nPRODEJNY: 666", "phone"),
        (ANY_DAY, "Telefon je 220-513-999.\nPRODEJNY: 666", "phone"),
        (ANY_DAY, "Napište na info@o2.cz.\nPRODEJNY: 666", "e-mail"),
        (NORMAL_DAY, "Open from 9 AM to 11 PM.\nPRODEJNY: 666", "time"),
        (NORMAL_DAY, "Otevřeno od 9 do 22 hodin.\nPRODEJNY: 666", "time"),
        (NORMAL_DAY, "Otevřeno 9.00-22.30.\nPRODEJNY: 666", "time"),
        (NORMAL_DAY, "Ve středu je zavřeno.\nPRODEJNY: 666", "closed"),
        (NEW_YEARS_EVE, "Otevřeno do 21:00.\nPRODEJNY: 666", "time"),  # right on other days
        (HOLIDAY, "Otevřeno 8:00-20:00.\nPRODEJNY: 656", "time"),
        (ANY_DAY, "The sea is wide. " * 30, "long answer"),
    ],
)
def test_catches_wrong_facts(find: Find, question: str, answer: str, problem: str) -> None:
    assert any(problem in found for found in check(find(question), answer))


def test_store_name_is_enough_only_for_the_right_town(find: Find) -> None:
    in_town = find("A co v Táboře?").stores
    chosen = parse_answer("OC Kaufland má otevřeno do 20:00.", in_town).stores
    assert [store.card.id for store in chosen] == ["692"]
    elsewhere = find("What are the opening hours of the O2 store in OC Tesco, Sušice?").stores
    assert "OC Tesco" in [store.card.name for store in elsewhere]
    assert parse_answer("There is no O2 store in OC Tesco, Sušice.", elsewhere).stores == []


@pytest.mark.parametrize(
    ("answer", "text", "ids"),
    [
        ("Klatovy.\nPRODEJNY: 858", "Klatovy.", ["858"]),
        ("Klatovy. PRODEJNY: 858.", "Klatovy.", ["858"]),
        ("Klatovy.\n**PRODEJNY:** 858", "Klatovy.", ["858"]),
        ("Klatovy, Domažlická 909. PRODEJNY: žádná", "Klatovy, Domažlická 909.", ["858"]),
        ("[858] Klatovy.\nPRODEJNY: 858", "Klatovy.", ["858"]),
        ("Volejte 602 432 275.", "Volejte 602 432 275.", ["858"]),
        ("Pište na klatovy@o2.cz.", "Pište na klatovy@o2.cz.", ["858"]),
        ("Je to Domažlická 909", "Je to Domažlická 909", ["858"]),
        ("Nemáme.\nPRODEJNY: 123", "Nemáme.", []),  # a number that was not sent
        ("Nemáme.\nPRODEJNY: žádná", "Nemáme.", []),
    ],
)
def test_finds_the_stores_an_answer_is_about(
    find: Find, answer: str, text: str, ids: list[str]
) -> None:
    parsed = parse_answer(answer, find("telefon do Klatov, O2 Klatovy").stores)
    assert (parsed.text, [store.card.id for store in parsed.stores]) == (text, ids)
