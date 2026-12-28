"""Compare the facts in the model's answer with the store records."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from case_study_rag.shared.api import FoundStore
from case_study_rag.shared.text import fold

_NUMBER = re.compile(r"\[\d+\] ?")  # copied from a record, means nothing to the user
# Small models often put it at the end of a sentence instead of on its own line.
_STORES_LINE = re.compile(r"\W*\bPRODEJNY\b\W*:([^\n]*)")

# Saying that there is no store there takes a sentence or two. Anything longer without a
# store is most likely something else, such as a poem.
MAX_WITHOUT_STORE = 350

_DATE = re.compile(r"\b\d{1,2}\. ?(?:0?[1-9]|1[0-2])\.(?: ?\d{4})?")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"\+?\d(?:[ ().\u00a0-]*\d){8,}")

_HALF = r"(?: ?(?P<half>[ap])\.? ?m\b\.?)"
_CLOCK = re.compile(rf"\b(?P<hour>\d{{1,2}})[:.](?P<minute>\d{{2}})(?!\d){_HALF}?", re.IGNORECASE)
_HOUR_HALF = re.compile(rf"\b(?P<hour>\d{{1,2}}){_HALF}", re.IGNORECASE)
# A number without minutes is a time only next to words such as "od 9 do 21 hodin".
_RANGE = re.compile(r"\b(\d{1,2}) ?(?:-|–|az|do|to|until|till) ?(\d{1,2})\b(?![:.]\d)")
_HOUR = re.compile(r"\b(?:od|do|from|until|till|at|v|ve) (\d{1,2})\b(?![:.]\d|\. ?[a-z\d])")
_CLOSED = re.compile(r"\b(zavren[aoyi]?|closed|nemaji otevreno|neni otevreno|not open)\b")


@dataclass(frozen=True)
class Parsed:
    text: str  # the answer without the line of store numbers
    stores: list[FoundStore]  # the stores it is about


def parse_answer(answer: str, sent: Sequence[FoundStore]) -> Parsed:
    """Split off "PRODEJNY: 666" and find the stores it names among those that were sent.

    If it names none, look for a store's street or label in the answer, then for its
    phone or e-mail, then for its name.
    """
    named = [id_ for line in _STORES_LINE.findall(answer) for id_ in re.findall(r"\d+", line)]
    text = _STORES_LINE.sub(_end_of_sentence, _NUMBER.sub("", answer)).strip()
    stores = (
        [store for store in sent if store.card.id in named]
        or [s for s in sent if _mentions(text, s.card.address.rsplit(",", 1)[0], s.label)]
        or [store for store in sent if _quotes_contact(text, store)]
        or [s for s in _with_telling_name(sent) if _mentions(text, s.card.name)]
    )
    return Parsed(text, stores)


def _quotes_contact(text: str, store: FoundStore) -> bool:
    numbers = {_digits(phone) for phone in _PHONE.findall(text)}
    emails = {email.lower() for email in _EMAIL.findall(text)}
    phone, email = store.card.phone, store.card.email
    return bool((phone and _digits(phone) in numbers) or (email and email.lower() in emails))


def _digits(phone: str) -> str:
    """The number without spaces and country code."""
    return re.sub(r"\D", "", phone)[-9:]


def _with_telling_name(sent: Sequence[FoundStore]) -> list[FoundStore]:
    """Stores whose name alone says which one is meant.

    Not those found only by similar text: "no store in OC Tesco, Sušice" is not about the
    OC Tesco in Břeclav.
    """
    names = Counter(store.card.name for store in sent)
    return [s for s in sent if names[s.card.name] == 1 and s.reason != "text"]


def _mentions(text: str, *names: str) -> bool:
    folded = fold(text)
    return any(re.search(rf"\b{re.escape(fold(name))}\b", folded) for name in names if name)


def _end_of_sentence(line: re.Match[str]) -> str:
    """The match also takes the punctuation before the line, so give that back."""
    before = line[0].split("PRODEJNY")[0].strip(" \n*_#-")
    return before + "\n"


def problems(parsed: Parsed, sent: Sequence[FoundStore], asked: Sequence[date]) -> list[str]:
    """Facts in the answer that are not in the stores' records. Empty means it passed.

    Compares with the stores the answer is about, or with all that were sent if it names none.

    If the question names a day, only the hours of that day count.
    """
    text, chosen, length = parsed.text, parsed.stores, len(parsed.text)
    stores = chosen or sent
    days = [day for store in stores for day in store.hours(asked)]
    open_minutes = {
        time.hour * 60 + time.minute for day in days for time in (day.opens, day.closes) if time
    }
    phones = {_digits(store.card.phone or "") for store in stores}
    emails = {(store.card.email or "").lower() for store in stores}
    found: list[str] = []

    # Take out each kind of fact once it is checked, so its digits are not read again.
    # Names and addresses go first: "28. října 159" is neither a date nor a time.
    for store in stores:
        for known in (store.card.address, store.card.name):
            text = text.replace(known, " ")
    text = _DATE.sub(" ", text)
    for email in _EMAIL.findall(text):
        if email.lower() not in emails:
            found.append(f"e-mail {email}")
    times, text = _exact_times(_EMAIL.sub(" ", text))
    for phone in _PHONE.findall(text):
        if _digits(phone) not in phones:
            found.append(f"phone {phone}")
    text = fold(_PHONE.sub(" ", text).replace("–", "-"))

    for shown, minutes in times + _bare_times(text):
        if not minutes & open_minutes:
            found.append(f"time {shown}")
    if not chosen and length > MAX_WITHOUT_STORE:
        found.append("long answer about no store")
    if _CLOSED.search(text) and all(day.opens for day in days):
        found.append("says closed")
    return found


type _Times = list[tuple[str, set[int]]]  # as written, and the minutes of the day it may mean


def _exact_times(text: str) -> tuple[_Times, str]:
    """Read times such as 9:00, 9.00 and 3 PM, and return the text without them."""
    times: _Times = []

    def read(m: re.Match[str]) -> str:
        parts = m.groupdict()
        hour = int(parts["hour"])
        if half := (parts["half"] or "").lower():
            hour = hour % 12 + (12 if half == "p" else 0)
        times.append((m[0].strip(), {hour * 60 + int(parts.get("minute") or 0)}))
        return " | "

    text = _CLOCK.sub(read, text)
    return times, _HOUR_HALF.sub(read, text)


def _bare_times(text: str) -> _Times:
    """Read hours without minutes. "until 9" may also mean 21:00."""
    times: _Times = []

    def read(m: re.Match[str]) -> str:
        for hour in m.groups():
            times.append((m[0], {int(hour) * 60, (int(hour) + 12) * 60}))
        return " | "

    _HOUR.sub(read, _RANGE.sub(read, text))
    return times
