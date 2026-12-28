"""Store cards: the facts shown under an answer, straight from the store's record."""

from collections.abc import Sequence
from datetime import date, time
from typing import Literal

from pydantic import BaseModel

from case_study_rag.stores import Store


class CardDay(BaseModel):
    date: date
    # Both are empty when the store is closed.
    opens: time | None
    closes: time | None
    # "regular" hours may be wrong on holidays, so the page shows a warning.
    source: Literal["dated", "regular"]


class StoreCard(BaseModel):
    id: str
    name: str
    address: str
    phone: str | None
    email: str | None
    days: list[CardDay]
    url: str
    map_link: str


def make_card(store: Store, days: Sequence[date]) -> StoreCard:
    address = f"{store.street}, {store.city}"
    return StoreCard(
        id=store.id,
        # Names end with the address, and some are nothing but the address.
        name=store.name.removesuffix(address).rstrip(", ") or f"O2 {store.city}",
        address=address,
        phone=store.phone,
        email=store.email,
        days=[_card_day(store, day) for day in days],
        url=store.url,
        map_link=f"/map?store={store.id}",
    )


def _card_day(store: Store, day: date) -> CardDay:
    found = store.hours_on(day)
    return CardDay(
        date=day,
        opens=found.hours.opens if found.hours else None,
        closes=found.hours.closes if found.hours else None,
        source=found.source,
    )
