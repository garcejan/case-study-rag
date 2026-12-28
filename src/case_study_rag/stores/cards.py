"""Store cards: the facts shown under an answer, straight from the store's record."""

from collections.abc import Sequence
from datetime import date

from case_study_rag.shared.api import CardDay, StoreCard
from case_study_rag.stores.export import Store


def make_card(store: Store, days: Sequence[date]) -> StoreCard:
    address = f"{store.street}, {store.city}"
    return StoreCard(
        id=store.id,
        # Names end with the address, and some are nothing but the address.
        name=store.name.removesuffix(address).rstrip(", ") or f"O2 {store.city}",
        address=address,
        phone=store.phone,
        email=store.email,
        days=card_days(store, days),
        url=store.url,
        map_link=f"/map?store={store.id}",
    )


def card_days(store: Store, days: Sequence[date]) -> list[CardDay]:
    return [_card_day(store, day) for day in days]


def _card_day(store: Store, day: date) -> CardDay:
    found = store.hours_on(day)
    return CardDay(
        date=day,
        opens=found.hours.opens if found.hours else None,
        closes=found.hours.closes if found.hours else None,
        source=found.source,
    )
