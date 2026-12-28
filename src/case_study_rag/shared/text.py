"""Text helpers."""

import unicodedata


def fold(text: str) -> str:
    """Lower case without diacritics: "Čestlice" becomes "cestlice"."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
