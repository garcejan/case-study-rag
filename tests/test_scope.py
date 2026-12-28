from collections.abc import Callable
from typing import Any

import pytest

from case_study_rag.answering.scope import is_english, on_topic
from case_study_rag.shared.api import FindResponse

Find = Callable[..., FindResponse]
Questions = dict[str, list[dict[str, Any]]]


def test_never_stops_a_store_question(find: Find, questions: Questions) -> None:
    texts = [q["text"] for q in questions["question"] if "previous" not in q]
    texts += [q["text"] for q in questions["no_store"]]
    assert [text for text in texts if not on_topic(text, find(text))] == []


def test_stops_most_off_topic_questions(find: Find, questions: Questions) -> None:
    texts = [q["text"] for q in questions["off_topic"]]
    passed = [text for text in texts if on_topic(text, find(text))]
    assert len(passed) <= 0.2 * len(texts), passed


@pytest.mark.parametrize(
    ("question", "english"),
    [
        ("What is the phone number in Klatovy?", True),
        ("Where can I find O2 stores in Liberec?", True),
        # The two questions from the assignment
        ("What are the opening hours of the O2 store in OC Tesco, Hrádecká 1310, Sušice?", True),
        ("jaké je telefonní číslo pro čestlickou pobočku O2?", False),
        ("O2 store Sušice, telefon", False),
        ("Kdy mají otevřeno v Klatovech?", False),
        ("31.12. Kladno Central, do kolika?", False),
        ("telefon Klatovy", False),
    ],
)
def test_recognises_english(question: str, english: bool) -> None:
    assert is_english(question) is english
