"""Answer a question with at most one model call, with checks before and after it."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, NotRequired, Protocol, cast

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelRequest,
    ModelResponse,
    hook_config,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.runtime import Runtime

from case_study_rag.answering.check import parse_answer, problems
from case_study_rag.answering.limits import RateLimit
from case_study_rag.answering.prompt import system_prompt
from case_study_rag.answering.scope import is_english, on_topic
from case_study_rag.shared.api import FindRequest, FindResponse, FoundStore, Status

HISTORY = 6  # messages the model sees, including the question
MAX_CARDS = 5
MAX_CHOSEN = 10
MIN_SCORE = 0.1  # below this, the words of the question say nothing about a store

# Czech, English
_REPLIES: dict[Status, tuple[str, str]] = {
    "off_topic": (
        "Umím poradit s adresami, kontakty a otevírací dobou prodejen O2. Které město vás zajímá?",
        "I can help with addresses, contacts and opening hours of O2 stores. Which town is it?",
    ),
    "too_broad": (
        "Hledám podle prodejny nebo města. Napište prosím, o které vám jde.",
        "I search by store or town. Please tell me which one you mean.",
    ),
    "check_failed": (
        "Tady jsou údaje přímo ze záznamu prodejny.",
        "Here are the details straight from the store's record.",
    ),
    "model_failed": (
        "Odpověď se teď nepodařilo připravit. Tady jsou nejbližší nalezené prodejny.",
        "I could not write an answer right now. Here are the closest matching stores.",
    ),
    "no_model": (
        "Tady jsou nejbližší nalezené prodejny.",
        "Here are the closest matching stores.",
    ),
}
_REPHRASE = (
    "Nejsem si jistý, kterou prodejnu myslíte. Zkuste prosím otázku napsat jinak, třeba s městem.",
    "I am not sure which store you mean. Please try asking in another way, for example with a town.",
)

log = logging.getLogger(__name__)


class Find(Protocol):
    async def __call__(self, request: FindRequest) -> FindResponse: ...


@dataclass
class Turn:
    """One question on its way through the middleware. Not saved in the conversation."""

    question: str
    found: FindResponse | None = None
    status: Status = "answered"
    chosen: list[FoundStore] = field(default_factory=list)

    @property
    def stores(self) -> FindResponse:
        assert self.found is not None  # noqa: S101 - Lookup always runs first
        return self.found

    def reply(self, status: Status) -> str:
        self.status = status
        return self.say(_REPLIES[status])

    def say(self, texts: tuple[str, str]) -> str:
        return texts[is_english(self.question)]


class Conversation(AgentState[Any]):
    """What is remembered between questions, besides the messages."""

    previous: NotRequired[list[str]]
    previous_days: NotRequired[list[str]]


type _Request = ModelRequest[Turn]
type _Handler = Callable[[ModelRequest[Turn]], Awaitable[ModelResponse[Any]]]


class Lookup(AgentMiddleware[Conversation, Turn]):
    """Before the model: find the stores the question may be about."""

    state_schema = Conversation

    def __init__(self, find: Find) -> None:
        super().__init__()
        self._find = find

    async def abefore_agent(
        self, state: Conversation, runtime: Runtime[Turn]
    ) -> dict[str, Any] | None:
        runtime.context.found = await self._find(
            FindRequest(
                question=runtime.context.question,
                previous=state.get("previous", []),
                previous_days=[date.fromisoformat(d) for d in state.get("previous_days", [])],
            )
        )
        return None


class ScopeCheck(AgentMiddleware[Conversation, Turn]):
    """Before the model: stop questions that are not about O2 stores.

    Only until the conversation has reached a store. After that, "and on Saturday?" would
    look off topic, so the model decides.
    """

    state_schema = Conversation

    @hook_config(can_jump_to=["end"])
    async def abefore_agent(
        self, state: Conversation, runtime: Runtime[Turn]
    ) -> dict[str, Any] | None:
        turn = runtime.context
        if state.get("previous"):
            return None
        if not on_topic(turn.question, turn.stores):
            return _stop(turn.reply("off_topic"))
        if not turn.stores.stores:
            return _stop(turn.reply("too_broad"))
        return None


class ModelCall(AgentMiddleware[Conversation, Turn]):
    """Around the model: add the records, limit the history and survive failures."""

    state_schema = Conversation

    def __init__(self, timeout: float, limit: RateLimit) -> None:
        super().__init__()
        self._timeout = timeout
        self._limit = limit

    async def awrap_model_call(
        self, request: _Request, handler: _Handler
    ) -> ModelResponse[Any] | AIMessage:
        turn = request.runtime.context
        started = time.perf_counter()
        try:
            if not self._limit.allow("model"):
                raise RuntimeError("too many model calls in the last minute")
            state = cast(Conversation, request.state)
            prompt = system_prompt(
                turn.stores, state.get("previous", []), english=is_english(turn.question)
            )
            async with asyncio.timeout(self._timeout):
                response = await handler(
                    request.override(
                        system_message=SystemMessage(prompt),
                        messages=_recent(request.messages),
                    )
                )
        except Exception as error:  # noqa: BLE001 - each provider has its own errors
            log.error("model failed after %.1f s: %r", time.perf_counter() - started, error)
            return AIMessage(turn.reply("model_failed"))
        usage = getattr(response.result[-1], "usage_metadata", None) or {}
        log.info(
            "model answered",
            extra={
                "fields": {
                    "ms": round((time.perf_counter() - started) * 1000),
                    "stores_sent": len(turn.stores.stores),
                    "tokens_in": usage.get("input_tokens"),
                    "tokens_out": usage.get("output_tokens"),
                }
            },
        )
        return response


class AnswerCheck(AgentMiddleware[Conversation, Turn]):
    """After the model: compare its facts with the records and remember the stores."""

    state_schema = Conversation

    async def aafter_agent(
        self, state: Conversation, runtime: Runtime[Turn]
    ) -> dict[str, Any] | None:
        turn = runtime.context
        if turn.status in ("off_topic", "too_broad"):
            return None
        update: dict[str, Any] = {}
        if turn.status == "answered":
            last = state["messages"][-1]
            text = self._checked(turn, last.text)
            # Same id, so it replaces the raw answer. Wrong facts never enter the history.
            update["messages"] = [AIMessage(text, id=last.id)]
        shown = turn.chosen or turn.stores.stores
        update["previous"] = [store.card.id for store in shown]
        update["previous_days"] = [day.date.isoformat() for day in shown[0].card.days]
        return update

    def _checked(self, turn: Turn, answer: str) -> str:
        found = turn.stores
        parsed = parse_answer(answer, found.stores)
        turn.chosen = parsed.stores[:MAX_CHOSEN]
        wrong = problems(parsed, found.stores, found.asked_days)
        if parsed.text and not wrong:
            return parsed.text
        log.warning("answer check failed: %s", ", ".join(wrong) or "empty answer")
        text = turn.reply("check_failed")
        return text if turn.chosen else turn.say(_REPHRASE)


class Assistant:
    def __init__(
        self,
        find: Find,
        model: BaseChatModel | None,
        *,
        timeout: float = 30,
        calls_per_minute: int = 60,
    ) -> None:
        self._find = find
        self._memory = InMemorySaver()
        self._agent = None
        if model is None:
            return
        self._agent = create_agent(
            model,
            tools=[],  # with no tools the model cannot loop: one call per question
            middleware=[
                Lookup(find),
                ScopeCheck(),
                ModelCall(timeout, RateLimit(calls_per_minute, seconds=60)),
                AnswerCheck(),
            ],
            context_schema=Turn,
            checkpointer=self._memory,
        )

    async def ask(self, question: str, conversation: str) -> tuple[str, Turn]:
        """Return the text for the user and the turn, which has the stores to show."""
        turn = Turn(question)
        if self._agent is None:
            turn.found = await self._find(FindRequest(question=question))
            text = turn.reply("no_model")
        else:
            state = await self._agent.ainvoke(
                {"messages": [HumanMessage(question)]},
                {"configurable": {"thread_id": conversation}},
                context=turn,
            )
            text = state["messages"][-1].text
        if turn.status in ("no_model", "model_failed"):
            turn.chosen = closest(turn.stores)
        return text, turn

    def forget(self, conversation: str) -> None:
        self._memory.delete_thread(conversation)


def closest(found: FindResponse) -> list[FoundStore]:
    """Choose stores without a model: the best matches, within the town if one is named."""
    in_town = [store for store in found.stores if store.city in found.towns]
    pool = sorted(in_town or found.stores, key=lambda store: -store.score)
    if pool and pool[0].score >= MIN_SCORE:
        pool = [store for store in pool if store.score >= pool[0].score / 2]
    else:
        # Only the town is known, or it is a follow-up about the stores shown before.
        pool = in_town or [store for store in pool if store.reason == "previous"]
    return pool[:MAX_CARDS]


def _stop(text: str) -> dict[str, Any]:
    return {"messages": [AIMessage(text)], "jump_to": "end"}


def _recent(messages: list[Any]) -> list[Any]:
    recent = messages[-HISTORY:]
    while recent and not isinstance(recent[0], HumanMessage):
        recent = recent[1:]
    return recent
