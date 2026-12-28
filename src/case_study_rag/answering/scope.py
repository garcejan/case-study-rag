"""Decide cheaply, before the model, whether a first question is about O2 stores."""

import re

from case_study_rag.shared.api import FindResponse
from case_study_rag.shared.text import fold

# A store found by this much of its name counts as on topic without any other word.
NAME_SCORE = 0.4
_TOPIC = re.compile(
    r"\b(o2|prodejn|prodejen|poboc|obchod|otevr|otevir|oteviraci|zavir|zavr|telefon|kontakt|"
    r"e?-?mail|adres|hodin|kde|kam|store|shop|branch|open|clos|hours|phone|address|where)"
)
_ENGLISH = re.compile(
    r"\b(what|when|where|which|who|how|is|are|does|the|you|your|have|there|can|and|in|about|"
    r"please|thanks|thank|hello|write|tell|until)\b"
)
# Also used in Czech, as in "O2 store Sušice", so only a hint when nothing is in Czech.
_ENGLISH_HINT = re.compile(r"\b(phone|open|stores?|shops?)\b")


def on_topic(question: str, found: FindResponse) -> bool:
    best = max((store.score for store in found.stores), default=0.0)
    return bool(_TOPIC.search(fold(question)) or found.towns or best >= NAME_SCORE)


def is_english(question: str) -> bool:
    """English questions often have Czech names in them, so accents alone do not decide."""
    folded = fold(question)
    if _ENGLISH.search(folded):
        return True
    return folded == question.lower() and _ENGLISH_HINT.search(folded) is not None
