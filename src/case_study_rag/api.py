"""What the two services send each other and the browser."""

import os
from datetime import date, datetime

from pydantic import BaseModel, Field

from case_study_rag.cards import StoreCard

MAX_QUESTION = 500


class Pod(BaseModel):
    """Where an answer came from. Shows which pod and node did the work."""

    pod: str
    node: str


class FindRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    previous: list[str] = Field(default=[], max_length=50)


class FoundStore(BaseModel):
    card: StoreCard
    city: str
    score: float
    reason: str


class FindResponse(BaseModel):
    stores: list[FoundStore]
    towns: list[str]
    exported_at: datetime
    is_fallback: bool
    today: date
    served_by: Pod


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)


class AskResponse(BaseModel):
    cards: list[StoreCard]
    # How many stores the cards were chosen from, for example 21 for a question about Praha.
    candidates: int
    exported_at: datetime
    is_fallback: bool
    web: Pod
    stores: Pod


def this_pod() -> Pod:
    """Kubernetes sets both variables. Elsewhere the answer says "local"."""
    return Pod(pod=os.environ.get("POD_NAME", "local"), node=os.environ.get("NODE_NAME", "local"))
