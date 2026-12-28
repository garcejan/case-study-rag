"""Turn the O2 export into clean store records with opening hours by date."""

import html
import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, ValidationError

log = logging.getLogger(__name__)

PRAGUE = ZoneInfo("Europe/Prague")
MIN_STORES = 100
MAX_BAD_SHARE = 0.05


class ExportError(Exception):
    """The export cannot be used."""


@dataclass(frozen=True)
class Hours:
    opens: time
    closes: time

    def __str__(self) -> str:
        return f"{self.opens:%H:%M}-{self.closes:%H:%M}"


@dataclass(frozen=True)
class DayHours:
    """Hours for one date. `hours` is None when the store is closed."""

    hours: Hours | None
    # "dated": published for this exact date. "regular": the usual hours for that
    # weekday, which may be wrong on holidays.
    source: Literal["dated", "regular"]


@dataclass(frozen=True)
class Store:
    id: str
    name: str
    city: str
    street: str
    phone: str | None
    email: str | None
    url: str
    latitude: float
    longitude: float
    dated_hours: dict[date, Hours | None]
    regular_hours: dict[int, Hours | None]  # by weekday, Monday is 0

    def hours_on(self, day: date) -> DayHours:
        if day in self.dated_hours:
            return DayHours(self.dated_hours[day], "dated")
        return DayHours(self.regular_hours[day.weekday()], "regular")


@dataclass(frozen=True)
class Dataset:
    exported_at: datetime
    stores: dict[str, Store]
    # True for the copy shipped with the app, used until the first download works.
    is_fallback: bool = False


# The parts of the export we rely on. Anything else in it is ignored.


class _RawDay(BaseModel):
    date: date
    opens: str = Field(alias="from")
    closes: str = Field(alias="to")
    status: Literal["Otevřeno", "Zavřeno"]

    def hours(self) -> Hours | None:
        if self.status == "Zavřeno":
            return None
        opens, closes = (
            datetime.strptime(value, "%H:%M").time() for value in (self.opens, self.closes)
        )
        if opens >= closes:
            raise ValueError(f"opens at {opens} but closes at {closes}")
        return Hours(opens, closes)


class _RawGps(BaseModel):
    latitude: float
    longitude: float


class _RawAddress(BaseModel):
    city: str = Field(min_length=1)
    street: str
    gps: _RawGps


class _RawPhone(BaseModel):
    country_code: str = Field(alias="countryCode")
    number: str


class _RawEmail(BaseModel):
    email: str


class _RawStore(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    address: _RawAddress
    phones: list[_RawPhone] = []  # one store has none
    emails: list[_RawEmail] = []
    url: str
    dated: list[_RawDay] = Field(alias="openingHoursRaw")
    regular: list[_RawDay] = Field(alias="openingHoursOriginal")


class _RawExport(BaseModel):
    exported_at: datetime = Field(alias="exportDate")
    premises: list[dict[str, Any]]


def prague_today() -> date:
    """Today in Czechia. Containers run in UTC, where the date changes later."""
    return datetime.now(PRAGUE).date()


def parse_export(
    content: bytes, today: date | None = None, *, is_fallback: bool = False
) -> Dataset:
    """Check and clean the export. With `today`, every store must have hours for that date.

    One broken store is skipped, so it cannot block an update for all the others.
    Too many broken stores mean the format has changed, so the whole export is refused.
    """
    try:
        export = _RawExport.model_validate_json(content)
    except ValidationError as error:
        raise ExportError(f"not a store export: {_short(error)}") from error

    stores: dict[str, Store] = {}
    problems: list[str] = []
    for raw in export.premises:
        try:
            store = _clean(raw, today, dated=not is_fallback)
            if store.id in stores:
                raise ValueError("duplicate id")
        except ValueError as error:  # includes pydantic's ValidationError
            problems.append(f"store {raw.get('id')}: {_short(error)}")
        else:
            stores[store.id] = store

    if len(problems) > MAX_BAD_SHARE * len(export.premises):
        raise ExportError(
            f"{len(problems)} of {len(export.premises)} stores are broken, first {problems[0]}"
        )
    if len(stores) < MIN_STORES:
        raise ExportError(f"only {len(stores)} stores, expected at least {MIN_STORES}")
    for problem in problems:
        log.warning("Skipped %s", problem)
    return Dataset(export.exported_at, stores, is_fallback)


def _clean(raw_store: dict[str, Any], today: date | None, *, dated: bool) -> Store:
    raw = _RawStore.model_validate(raw_store)
    dated_hours = {day.date: day.hours() for day in raw.dated}
    regular_hours = {day.date.weekday(): day.hours() for day in raw.regular}
    if len(regular_hours) != 7:
        raise ValueError("regular hours do not cover the whole week")
    if today and today not in dated_hours:
        raise ValueError(f"no hours for {today}")
    return Store(
        id=raw.id,
        name=_text(raw.name),
        city=_text(raw.address.city),
        street=_text(raw.address.street),
        phone=_phone(raw.phones[0]) if raw.phones else None,
        email=raw.emails[0].email if raw.emails else None,
        url=raw.url,
        latitude=raw.address.gps.latitude,
        longitude=raw.address.gps.longitude,
        # An old copy may have outdated exceptions, so it only gives regular hours.
        dated_hours=dated_hours if dated else {},
        regular_hours=regular_hours,
    )


def _text(value: str) -> str:
    return " ".join(html.unescape(value).split())


def _phone(phone: _RawPhone) -> str:
    """Format 220513272 as +420 220 513 272."""
    digits = phone.number.replace(" ", "")
    groups = [digits[i : i + 3] for i in range(0, len(digits), 3)]
    return " ".join([f"+{phone.country_code}", *groups])


def _short(error: ValueError) -> str:
    if isinstance(error, ValidationError):
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        return f"{where or 'content'}: {first['msg']}"
    return str(error)
