"""The `web` service: takes a question and answers it. For now with store cards only."""

import logging
import os

import httpx
from fastapi import FastAPI, HTTPException

from case_study_rag.api import AskRequest, AskResponse, FindResponse, FoundStore, this_pod
from case_study_rag.logs import REQUEST_ID, log_requests, request_id, serve, set_up_logs

MAX_CARDS = 5
MIN_SCORE = 0.1  # below this, the words of the question say nothing about a store
STORES_TIMEOUT = httpx.Timeout(5.0, connect=1.0)

log = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Build the service. STORES_URL is the address of the `stores` service."""
    set_up_logs("web")
    return build_app(os.environ["STORES_URL"])


def main() -> None:
    serve(create_app())


def build_app(stores_url: str, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    app = FastAPI(title="O2 store assistant")
    log_requests(app, trust_request_id=False)

    @app.get("/healthz")
    @app.get("/readyz")
    def healthz() -> dict[str, str]:
        """Does not depend on `stores`, because web can still explain that it is down."""
        return {"status": "ok"}

    @app.post("/ask")
    async def ask(request: AskRequest) -> AskResponse:
        found = await _find(request.question)
        chosen, candidates = closest(found)
        return AskResponse(
            cards=[store.card for store in chosen],
            candidates=candidates,
            exported_at=found.exported_at,
            is_fallback=found.is_fallback,
            web=this_pod(),
            stores=found.served_by,
        )

    async def _find(question: str) -> FindResponse:
        # A new client per question means a new connection, so Kubernetes can pick a
        # different `stores` pod each time. A reused connection would stay with one pod.
        try:
            async with httpx.AsyncClient(
                base_url=stores_url, timeout=STORES_TIMEOUT, transport=transport
            ) as client:
                response = await client.post(
                    "/find",
                    json={"question": question},
                    headers={REQUEST_ID: request_id.get() or ""},
                )
                response.raise_for_status()
                return FindResponse.model_validate_json(response.content)
        except (httpx.HTTPError, ValueError) as error:
            log.error("stores service failed: %r", error)
            raise HTTPException(
                503, "Store data is not available right now. Please try again in a moment."
            ) from error

    return app


def closest(found: FindResponse) -> tuple[list[FoundStore], int]:
    """Choose cards without a model: the best matches, within the town if one is named."""
    in_town = [store for store in found.stores if store.city in found.towns]
    pool = sorted(in_town or found.stores, key=lambda store: -store.score)
    if not pool:
        return [], 0
    if pool[0].score >= MIN_SCORE:
        chosen = [store for store in pool if store.score >= pool[0].score / 2]
    else:
        chosen = in_town  # only the town is known, so show its stores
    return chosen[:MAX_CARDS], len(pool)
