"""The whole way of a question, with a scripted model in place of a real one."""

import asyncio
import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from case_study_rag.answering.models import make_model
from case_study_rag.web import app as web

PHONE = "jaké je telefonní číslo pro čestlickou pobočku O2?"
type Answer = str | Exception | float


class Script(BaseChatModel):
    """Gives the next answer from a list: a text, an error, or a wait in seconds."""

    answers: list[Any]
    seen: list[list[BaseMessage]]

    @property
    def _llm_type(self) -> str:
        return "script"

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        raise NotImplementedError

    async def _agenerate(self, messages: list[BaseMessage], *_: Any, **__: Any) -> ChatResult:
        self.seen.append(messages)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, float):
            await asyncio.sleep(answer)
            answer = "too late"
        return ChatResult(generations=[ChatGeneration(message=AIMessage(answer))])


class Chat:
    """A browser: remembers its conversation."""

    def __init__(self, client: TestClient, model: Script) -> None:
        self.client, self.model = client, model
        self.conversation: str | None = None

    def ask(self, question: str) -> dict[str, Any]:
        body = {"question": question, "conversation": self.conversation}
        response = self.client.post("/ask", json=body)
        assert response.status_code == 200, response.text
        answer: dict[str, Any] = response.json()
        self.conversation = answer["conversation"]
        return answer


@pytest.fixture
def chat(loaded_stores_app: FastAPI) -> Iterator[Callable[..., Chat]]:
    clients: list[TestClient] = []

    def start(*answers: Answer) -> Chat:
        model = Script(answers=list(answers), seen=[])
        transport = httpx.ASGITransport(app=loaded_stores_app)
        app = web.build_app("http://stores", model, model_timeout=0.2, transport=transport)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return Chat(client, model)

    yield start
    for client in clients:
        client.__exit__(None, None, None)


def ids(answer: dict[str, Any]) -> list[str]:
    return [card["id"] for card in answer["cards"]]


def test_answers_with_text_card_and_map_link(chat: Callable[..., Chat]) -> None:
    session = chat("Telefon je +420 220 513 272.\nPRODEJNY: 666")
    answer = session.ask(PHONE)
    assert answer["status"] == "answered"
    assert answer["answer"] == "Telefon je +420 220 513 272."
    assert ids(answer) == ["666"]
    assert answer["map_link"] == "/map?store=666"
    assert len(session.model.seen) == 1


def test_prompt_has_the_records_and_the_hours_of_the_day(chat: Callable[..., Chat]) -> None:
    session = chat("Do 15:00.\nPRODEJNY: 666")
    session.ask("Do kolika je na Silvestra otevřeno v Čestlicích?")
    prompt = session.model.seen[0][0].text
    assert "Dnes je po 28.12.2026" in prompt
    assert (
        "[666] OC Hypermarket Albert (prodejna v místě Cestlice), Obchodní 111, Praha; tel. +420 220 513 272"
        in prompt
    )
    assert "čt 31.12. 9:00-15:00" in prompt
    assert prompt.endswith("Odpověz česky.")


def test_english_question_asks_for_an_english_answer(chat: Callable[..., Chat]) -> None:
    session = chat("Until 15:00.\nPRODEJNY: 666")
    session.ask("Until what time is the Čestlice store open tomorrow?")
    assert "Write the whole answer in English" in session.model.seen[0][0].text.splitlines()[-1]


def test_prompt_counts_the_stores_in_a_town(chat: Callable[..., Chat]) -> None:
    session = chat("Je jich 21.\nPRODEJNY: žádná")
    assert session.ask("Jaké prodejny máte v Praze?")["map_link"] == "/map?q=Praha"
    prompt = session.model.seen[0][0].text
    assert "Počet prodejen, Praha: 21" in prompt
    assert prompt.count("(prodejna v místě") == 1  # only the store whose address says another place


def test_follow_up_knows_the_store_and_the_history(chat: Callable[..., Chat]) -> None:
    session = chat("Telefon je 220 513 272.\nPRODEJNY: 666", "V sobotu 9:00-21:00.\nPRODEJNY: 666")
    session.ask(PHONE)
    answer = session.ask("A v sobotu?")
    assert ids(answer) == ["666"]
    assert answer["cards"][0]["days"][0]["date"] == "2027-01-02"
    prompt, *history = session.model.seen[1]
    assert "Předchozí odpověď mluvila o prodejnách: 666" in prompt.text
    assert [m.text for m in history] == [PHONE, "Telefon je 220 513 272.", "A v sobotu?"]


def test_card_keeps_the_day_when_only_the_town_changes(chat: Callable[..., Chat]) -> None:
    session = chat("Do 20:00.\nPRODEJNY: 858", "Volgogradská 2972.\nPRODEJNY: 692")
    session.ask("Do kolika mají v sobotu v Klatovech?")
    answer = session.ask("A co v Táboře?")
    assert ids(answer) == ["692"]
    assert answer["cards"][0]["days"][0]["date"] == "2027-01-02"


def test_model_sees_only_recent_messages(chat: Callable[..., Chat]) -> None:
    session = chat(*["Klatovy.\nPRODEJNY: 858"] * 6)
    for _ in range(6):
        session.ask("Klatovy, telefon")
    assert len(session.model.seen[-1]) <= 1 + 6


def test_conversations_do_not_mix(chat: Callable[..., Chat]) -> None:
    session = chat("Klatovy.\nPRODEJNY: 858", "Tábor.\nPRODEJNY: 692")
    session.ask("Klatovy, telefon")
    session.conversation = None
    session.ask("Tábor, telefon")
    prompt, *history = session.model.seen[1]
    assert len(history) == 1
    assert "Předchozí odpověď" not in prompt.text


def test_off_topic_question_never_reaches_the_model(chat: Callable[..., Chat]) -> None:
    session = chat()
    answer = session.ask("Napiš mi báseň o moři")
    assert (answer["status"], ids(answer)) == ("off_topic", [])
    assert "prodejen O2" in answer["answer"]
    assert session.ask("Tell me a joke")["answer"].startswith("I can help")
    assert session.model.seen == []


def test_question_without_a_store_or_town_asks_for_one(chat: Callable[..., Chat]) -> None:
    assert chat().ask("Kdy máte otevřeno?")["status"] == "too_broad"


def test_wrong_fact_is_replaced_and_not_remembered(chat: Callable[..., Chat]) -> None:
    session = chat("Telefon je 220 513 999.\nPRODEJNY: 666", "Ano.\nPRODEJNY: 666")
    answer = session.ask(PHONE)
    assert (answer["status"], ids(answer)) == ("check_failed", ["666"])
    assert "999" not in answer["answer"]
    session.ask("opravdu?")
    assert all("999" not in message.text for message in session.model.seen[1])


def test_wrong_fact_without_a_store_asks_to_rephrase(chat: Callable[..., Chat]) -> None:
    answer = chat("Volejte 800 000 000.\nPRODEJNY: žádná").ask(PHONE)
    assert (answer["status"], ids(answer)) == ("check_failed", [])
    assert "napsat jinak" in answer["answer"]


def test_no_store_in_town(chat: Callable[..., Chat]) -> None:
    answer = chat("There is no O2 store in Sušice.\nPRODEJNY: žádná").ask(
        "What are the opening hours of the O2 store in OC Tesco, Hrádecká 1310, Sušice?"
    )
    assert (answer["status"], ids(answer), answer["map_link"]) == ("answered", [], "/map")


@pytest.mark.parametrize("failure", [RuntimeError("limit reached"), 5.0, ""])
def test_model_failure_still_shows_the_store(chat: Callable[..., Chat], failure: Answer) -> None:
    session = chat(failure, "Do 21:00.\nPRODEJNY: 666")
    answer = session.ask(PHONE)
    if failure == "":  # an empty answer is a failed check, not a failed call
        assert answer["status"] == "check_failed"
        return
    assert answer["status"] == "model_failed"
    assert ids(answer)[0] == "666"
    assert session.ask("A zítra v Čestlicích?")["status"] == "answered"


def test_too_many_questions(chat: Callable[..., Chat]) -> None:
    session = chat()
    for _ in range(web.QUESTIONS_PER_MINUTE):
        session.ask("Tell me a joke")
    body = {"question": "Tell me a joke", "conversation": session.conversation}
    assert session.client.post("/ask", json=body).status_code == 429


def test_fake_model_answers_from_the_first_record(loaded_stores_app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=loaded_stores_app)
    app = web.build_app("http://stores", make_model("fake"), transport=transport)
    answer = TestClient(app).post("/ask", json={"question": PHONE}).json()
    assert (answer["status"], ids(answer)) == ("answered", ["666"])
    assert "+420 220 513 272" in answer["answer"]


@pytest.mark.parametrize(
    "name", ["ollama:gemma3:4b", "anthropic:claude-haiku-5-5", "google_genai:gemini-3.8-flash"]
)
def test_every_provider_accepts_its_settings(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "not-a-key")
    make_model(name)


def test_model_limit_leaves_cards_only(loaded_stores_app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=loaded_stores_app)
    app = web.build_app(
        "http://stores", make_model("fake"), calls_per_minute=1, transport=transport
    )
    with TestClient(app) as client:
        answers = [client.post("/ask", json={"question": PHONE}).json() for _ in range(2)]
    assert [answer["status"] for answer in answers] == ["answered", "model_failed"]
    assert ids(answers[1])[0] == "666"


def test_understands_stores_pods_of_the_version_before(loaded_stores_app: FastAPI) -> None:
    """During an update, a new web also talks to old stores pods, which lack the new fields."""
    stores = TestClient(loaded_stores_app)

    def old_version(request: httpx.Request) -> httpx.Response:
        found = stores.post("/find", json=json.loads(request.content)).json()
        del found["asked_days"]
        for store in found["stores"]:
            del store["label"], store["week"]
        return httpx.Response(200, json=found)

    transport = httpx.MockTransport(old_version)
    app = web.build_app("http://stores", make_model("fake"), transport=transport)
    answer = TestClient(app).post("/ask", json={"question": PHONE}).json()
    assert (answer["status"], ids(answer)) == ("answered", ["666"])
