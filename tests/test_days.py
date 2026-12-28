from datetime import date

import pytest

from case_study_rag.stores.days import days_in

MONDAY = date(2026, 12, 28)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Do kolika máte dneska?", ["2026-12-28"]),
        ("a zítra?", ["2026-12-29"]),
        ("pozítří", ["2026-12-30"]),
        ("the day after tomorrow", ["2026-12-30"]),
        ("ve středu", ["2026-12-30"]),
        ("v pondělí", ["2026-12-28"]),  # today counts
        ("v pondělí a v úterý", ["2026-12-28", "2026-12-29"]),
        ("příští středu", ["2027-01-06"]),
        ("next Friday", ["2027-01-08"]),
        ("o víkendu", ["2027-01-02", "2027-01-03"]),
        ("next weekend", ["2027-01-09", "2027-01-10"]),
        ("na Silvestra", ["2026-12-31"]),
        ("on New Year's Eve", ["2026-12-31"]),
        ("na Nový rok", ["2027-01-01"]),
        ("31.12.", ["2026-12-31"]),
        ("31.12", ["2026-12-31"]),
        ("2. 1. 2027", ["2027-01-02"]),
        ("2. ledna", ["2027-01-02"]),
        ("January 2nd", ["2027-01-02"]),
        ("Dec 31", ["2026-12-31"]),
        ("v pátek 8. ledna", ["2027-01-08"]),  # one date, not also the coming Friday
    ],
)
def test_finds_days(question: str, expected: list[str]) -> None:
    assert [str(day) for day in days_in(question, MONDAY)] == expected


@pytest.mark.parametrize(
    "question",
    [
        "Jaký je telefon na středisko?",
        "Máte otevřeno od 9.30 do 12.00?",
        "otevřeno do 9.10",
        "prodejna 28. října 159, Nový Jičín",
        "30.2.",
        "",
    ],
)
def test_finds_no_day(question: str) -> None:
    assert days_in(question, MONDAY) == []
