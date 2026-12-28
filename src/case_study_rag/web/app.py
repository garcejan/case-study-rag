"""The `web` service: takes a question and answers it."""

import logging
import os
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from langchain_core.language_models import BaseChatModel

from case_study_rag.answering.assistant import Assistant, Turn
from case_study_rag.answering.limits import RateLimit, Sessions
from case_study_rag.answering.models import make_model
from case_study_rag.shared.api import AskRequest, AskResponse, FindRequest, FindResponse, this_pod
from case_study_rag.shared.logs import REQUEST_ID, log_requests, request_id, serve, set_up_logs

STORES_TIMEOUT = httpx.Timeout(5.0, connect=1.0)
QUESTIONS_PER_MINUTE = 20

log = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Build the service from environment variables.

    STORES_URL: address of the `stores` service.
    MODEL: for example "ollama:gemma3:4b", or "fake". Without it, answers are only store cards.
    MODEL_TIMEOUT: seconds to wait for the model.
    MODEL_CALLS_PER_MINUTE: for all users together. Above it, answers are only store cards.
    """
    set_up_logs("web")
    name = os.environ.get("MODEL")
    log.info("model: %s", name or "none")
    return build_app(
        os.environ["STORES_URL"],
        make_model(name) if name else None,
        model_timeout=float(os.environ.get("MODEL_TIMEOUT", "30")),
        calls_per_minute=int(os.environ.get("MODEL_CALLS_PER_MINUTE", "60")),
    )


def main() -> None:
    serve(create_app())


def build_app(
    stores_url: str,
    model: BaseChatModel | None = None,
    *,
    model_timeout: float = 30,
    calls_per_minute: int = 60,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    app = FastAPI(title="O2 store assistant")
    log_requests(app, trust_request_id=False)

    async def find(request: FindRequest) -> FindResponse:
        # A new client per question means a new connection, so Kubernetes can pick a
        # different `stores` pod each time. A reused connection would stay with one pod.
        try:
            async with httpx.AsyncClient(
                base_url=stores_url, timeout=STORES_TIMEOUT, transport=transport
            ) as client:
                response = await client.post(
                    "/find",
                    json=request.model_dump(mode="json"),
                    headers={REQUEST_ID: request_id.get() or ""},
                )
                response.raise_for_status()
                return FindResponse.model_validate_json(response.content)
        except (httpx.HTTPError, ValueError) as error:
            log.error("stores service failed: %r", error)
            raise HTTPException(
                503, "Store data is not available right now. Please try again in a moment."
            ) from error

    assistant = Assistant(find, model, timeout=model_timeout, calls_per_minute=calls_per_minute)
    limit = RateLimit(QUESTIONS_PER_MINUTE, seconds=60)

    def forget(conversation: str) -> None:
        assistant.forget(conversation)
        limit.forget(conversation)

    sessions = Sessions(forget)

    @app.get("/healthz")
    @app.get("/readyz")
    def healthz() -> dict[str, str]:
        """Does not depend on `stores`, because web can still explain that it is down."""
        return {"status": "ok"}

    @app.post("/ask")
    async def ask(request: AskRequest) -> AskResponse:
        conversation = request.conversation or uuid4()
        session = sessions.use(str(conversation))
        if not limit.allow(str(conversation)):
            raise HTTPException(429, "Too many questions. Please wait a minute.")
        async with session.lock:
            text, turn = await assistant.ask(request.question, str(conversation))
        log.info(
            "answered",
            extra={"fields": {"status": turn.status, "stores_shown": len(turn.chosen)}},
        )
        found = turn.stores
        return AskResponse(
            answer=text,
            status=turn.status,
            cards=[store.card for store in turn.chosen],
            map_link=_map_link(turn),
            conversation=conversation,
            exported_at=found.exported_at,
            is_fallback=found.is_fallback,
            web=this_pod(),
            stores=found.served_by,
        )

    return app


def _map_link(turn: Turn) -> str:
    if len(turn.chosen) == 1:
        return turn.chosen[0].card.map_link
    if len(turn.stores.towns) == 1:
        return f"/map?q={quote(turn.stores.towns[0])}"
    return "/map"
