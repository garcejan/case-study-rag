"""Find the stores a question may be about: text search plus a match on the town."""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from case_study_rag.stores import Dataset, Store

TOP = 5
# English names and spellings that share too few letters with the Czech ones.
ALIASES = {
    "pilsen": "plzen",
    "prague": "praha",
    "wenceslas square": "vaclavske namesti",
}
# The export does not say which part of Praha a store is in, so a district brings in all
# Praha stores and the model picks by address. Left out: districts that a store has in its
# own name, such as Zličín, because the text search finds those.
PRAHA_DISTRICTS = """
    barrandov bohnice branik brevnov bubenec cakovice dablice dejvice haje hloubetin
    hlubocepy holesovice hostivar jinonice kamyk karlin kbely kobylisy kosire krc kunratice
    letna lhotka liben libus malesice michle modrany motol nusle opatov pocernice podoli
    prosek radlice repy ruzyne sporilov stodulky strasnice stresovice strizkov suchdol troja
    uhrineves veleslavin vinohrady vokovice vrsovice vysehrad vysocany zabehlice zbraslav
    zizkov
""".split()
# Czech endings without diacritics: nouns and adjectives, then "-ský" and "-cký" forms.
_ENDING = re.compile(
    r"[aeiouy]?|[aeiouy][mu]|ou|[aeiy]ch|eho|emu|ami"
    r"|(e|en)?(sk|ck|k)(a|e|y|ou|eho|emu|em|ym|ych)"
)


@dataclass(frozen=True)
class Match:
    store: Store
    score: float  # text similarity, 0 to 1
    reason: str  # "text", "town" or "previous"


def fold(text: str) -> str:
    """Lower case without diacritics: "Čestlice" becomes "cestlice"."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


def trigrams(text: str) -> Counter[str]:
    """Count three-letter groups per word, so different endings still share most of them."""
    counts: Counter[str] = Counter()
    for word in words(text):
        padded = f" {word} "
        counts.update(padded[i : i + 3] for i in range(len(padded) - 2))
    return counts


class StoreIndex:
    """The store data with a search index over it. Never changes, so it is safe to share."""

    def __init__(self, data: Dataset) -> None:
        self.data = data
        documents = {store.id: trigrams(_searchable(store)) for store in data.stores.values()}
        in_stores = Counter(group for document in documents.values() for group in document)
        # Groups found in few stores say more about which store is meant.
        self._weights = {g: math.log(len(documents) / n) for g, n in in_stores.items()}
        self._vectors = {id_: self._vector(document) for id_, document in documents.items()}

    def find(self, question: str, previous: Iterable[str] = ()) -> list[Match]:
        """Return stores for the model to choose from, best text matches first.

        `previous` are the stores of the last answer. They are always included, because
        "and on Saturday?" does not say which store it is about.
        """
        scores = self._scores(_expand(question))
        ranked = sorted(scores, key=lambda id_: (-scores[id_], id_))
        reasons = dict.fromkeys(ranked[:TOP], "text")
        towns = self.towns_in(question)
        for store in self.data.stores.values():
            if store.city in towns:
                reasons.setdefault(store.id, "town")
        for id_ in previous:
            if id_ in scores:  # a store may disappear with a refresh
                reasons.setdefault(id_, "previous")
        return [Match(self.data.stores[i], scores[i], reason) for i, reason in reasons.items()]

    def _vector(self, counts: Counter[str]) -> dict[str, float]:
        vector = {g: n * self._weights[g] for g, n in counts.items() if g in self._weights}
        length = math.sqrt(sum(x * x for x in vector.values())) or 1.0
        return {g: x / length for g, x in vector.items()}

    def _scores(self, question: str) -> dict[str, float]:
        query = self._vector(trigrams(question))
        return {
            id_: sum(weight * vector.get(g, 0.0) for g, weight in query.items())
            for id_, vector in self._vectors.items()
        }

    def towns_in(self, question: str) -> set[str]:
        """Towns with a store that the question names. A Praha district counts as Praha."""
        asked = words(_expand(question))
        towns = {store.city: _town_words(store.city) for store in self.data.stores.values()}
        named = {city: ws for city, ws in towns.items() if all(_asked_for(w, asked) for w in ws)}
        # "Nový Jičín" also contains "Jičín": keep only the longer name.
        found = {c for c, ws in named.items() if not any(ws < other for other in named.values())}
        if not found and any(_asked_for(district, asked) for district in PRAHA_DISTRICTS):
            found = {"Praha"}
        return found


def _searchable(store: Store) -> str:
    # The e-mail is the only place that names some towns, such as Cestlice@o2.cz.
    mailbox = (store.email or "").split("@")[0].replace("_", " ")
    return f"{store.name} {mailbox}"


def _expand(question: str) -> str:
    folded = fold(question)
    return " ".join([question, *(czech for name, czech in ALIASES.items() if name in folded)])


def _town_words(city: str) -> frozenset[str]:
    return frozenset(word for word in words(city) if len(word) > 2)


def _asked_for(name: str, asked: list[str]) -> bool:
    """Whether the question contains this name in any case: Písek, Písku, písecká."""
    return any(
        word.startswith(stem) and _ENDING.fullmatch(word[len(stem) :])
        for stem in _stems(name)
        for word in asked
    )


def _stems(name: str) -> set[str]:
    stem = name.rstrip("aeiouy")
    stems = {stem}
    if len(stem) > 3 and stem[-2] == "e":  # Písek - Písku, Liberec - Liberci, Plzeň - Plzni
        stems.add(stem[:-2] + stem[-1])
    if stem.endswith("h"):  # Praha - Praze
        stems.add(stem[:-1] + "z")
    if stem.endswith("uv"):  # Havlíčkův - Havlíčkově
        stems.add(stem[:-2] + "ov")
    return stems
