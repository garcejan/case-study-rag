"""Find which dates a Czech or English question asks about."""

import re
from datetime import date, timedelta

from case_study_rag.shared.text import fold

# All patterns match text without diacritics.
_WEEKDAYS = [
    r"pondel(i|ky|cich)|mondays?",
    r"uter(y|ky|ni|cich)|tuesdays?",
    r"stred(a|u|y|e|ach)|wednesdays?",
    r"ctvrt(ek|ku|ky|cich)|thursdays?",
    r"pat(ek|ku|ky|cich)|fridays?",
    r"sobot(a|u|y|e|ach)|saturdays?",
    r"nedel(e|i|ich)|sundays?",
]
_WEEKEND = r"vikend\w*|weekends?"
_RELATIVE = [
    (r"dnes(ka)?|today|tonight", 0),
    (r"zitra|zejtra|(?<!after )tomorrow", 1),
    (r"pozitri|day after tomorrow", 2),
]
_HOLIDAYS = [
    (r"silvestr\w*|new year'?s eve", (12, 31)),
    (r"nov(y|eho|em) ro(k|ku|ce)|new year'?s day", (1, 1)),
    (r"stedr(y|ej|eho|em) (den|dne|dnu|vecer)|christmas eve", (12, 24)),
]
_MONTHS_CS = (
    "ledna unora brezna dubna kvetna cervna cervence srpna zari rijna listopadu prosince".split()
)
_MONTHS_EN = (
    "january february march april may june july august september october november december".split()
)
_MONTHS = {name: i % 12 + 1 for i, name in enumerate([*_MONTHS_CS, *_MONTHS_EN])}
_MONTHS |= {name[:3]: i + 1 for i, name in enumerate(_MONTHS_EN)}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))

# "31.12." or "31.12.2026". Without the last dot it may be a time, such as 9.10, so then
# the first number must be too large for an hour.
_NUMERIC_DATE = re.compile(r"\b(?:(\d{1,2})\. ?(\d{1,2})\.|(2[5-9]|3[01])\. ?(\d{1,2})\b)")
# Not "28. října 159", which is a street with a house number.
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:\.|st|nd|rd|th)? ?({_MONTH})\b(?! \d{{1,3}}\b)")
_MONTH_DAY = re.compile(rf"\b({_MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?\b")


def days_in(question: str, today: date) -> list[date]:
    """Return the dates the question names, in order. Empty if it names none.

    A weekday means its next occurrence, today included. "příští" or "next" moves it to
    the next calendar week. A date without a year is the next one to come.
    """
    text = fold(question)
    exact = {today + timedelta(days=n) for pattern, n in _RELATIVE if _has(pattern, text)}
    exact |= {
        day
        for month, day_of_month in _month_days(text)
        if (day := _upcoming(month, day_of_month, today))
    }

    weekdays = {i for i, pattern in enumerate(_WEEKDAYS) if _has(pattern, text)}
    # In "Friday 8 January" the weekday only repeats what the date says.
    weekdays -= {day.weekday() for day in exact}
    if _has(_WEEKEND, text):
        weekdays |= {5, 6}
    next_monday = today + timedelta(days=7 - today.weekday())
    for weekday in weekdays:
        pattern = _WEEKDAYS[weekday] + (f"|{_WEEKEND}" if weekday > 4 else "")
        if _has(rf"(pristi|next) ({pattern})", text):
            exact.add(next_monday + timedelta(days=weekday))
        else:
            exact.add(today + timedelta(days=(weekday - today.weekday()) % 7))
    return sorted(exact)


def _month_days(text: str) -> list[tuple[int, int]]:
    found = [month_day for pattern, month_day in _HOLIDAYS if _has(pattern, text)]
    for m in _NUMERIC_DATE.finditer(text):
        found.append((int(m[2] or m[4]), int(m[1] or m[3])))
    found += [(_MONTHS[m[2]], int(m[1])) for m in _DAY_MONTH.finditer(text)]
    found += [(_MONTHS[m[1]], int(m[2])) for m in _MONTH_DAY.finditer(text)]
    return found


def _has(pattern: str, text: str) -> bool:
    return re.search(rf"\b({pattern})\b", text) is not None


def _upcoming(month: int, day: int, today: date) -> date | None:
    for year in (today.year, today.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:  # not a date, for example 30.2.
            return None
        if candidate >= today:
            return candidate
    return None
