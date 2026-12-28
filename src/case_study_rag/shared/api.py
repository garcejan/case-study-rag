"""What the two services send each other and the browser."""

import os
from collections.abc import Sequence
from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

MAX_QUESTION = 500


class Pod(BaseModel):
    """Where an answer came from. Shows which pod and node did the work."""

    pod: str
    node: str


class FindRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    # Both come from the previous answer, for follow-ups such as "and in Tábor?".
    previous: list[str] = Field(default=[], max_length=50)
    previous_days: list[date] = Field(default=[], max_length=14)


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


class FoundStore(BaseModel):
    card: StoreCard
    city: str
    score: float
    reason: str
    # During an update, a new `web` also gets answers from `stores` pods of the version
    # before. So every field added later needs a default.
    label: str = ""  # O2's own short name from the e-mail, such as "Cestlice"
    week: list[CardDay] = []  # the coming seven days

    def hours(self, asked: Sequence[date]) -> list[CardDay]:
        """Hours on the days asked about, or for the whole week if there are none."""
        return [day for day in self.card.days if day.date in asked] or self.week or self.card.days


class FindResponse(BaseModel):
    stores: list[FoundStore]
    towns: list[str]
    exported_at: datetime
    is_fallback: bool
    today: date
    served_by: Pod
    asked_days: list[date] = []  # empty if the question names no day


class MapStore(BaseModel):
    card: StoreCard  # with the hours of the coming seven days
    city: str
    latitude: float
    longitude: float


class MapResponse(BaseModel):
    stores: list[MapStore]
    exported_at: datetime
    is_fallback: bool


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    # Returned with the first answer. Send it back to continue the same conversation.
    conversation: UUID | None = None


Status = Literal[
    "answered",
    "off_topic",  # stopped before the model
    "too_broad",  # names no store or town
    "check_failed",  # the answer did not match the store data, so only facts are shown
    "model_failed",  # timeout, limit or error
    "no_model",  # the app runs without a model
]


class AskResponse(BaseModel):
    answer: str
    status: Status
    cards: list[StoreCard]
    map_link: str
    conversation: UUID
    exported_at: datetime
    is_fallback: bool
    web: Pod
    stores: Pod


def this_pod() -> Pod:
    """Kubernetes sets both variables. Elsewhere the answer says "local"."""
    return Pod(pod=os.environ.get("POD_NAME", "local"), node=os.environ.get("NODE_NAME", "local"))
