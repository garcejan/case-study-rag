import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

SNAPSHOT = Path(__file__).parents[1] / "data" / "raw" / "export_2026-12-28.json"
TODAY = date(2026, 12, 28)


@pytest.fixture
def export() -> dict[str, Any]:
    """The saved export as a fresh copy that a test may change."""
    content: dict[str, Any] = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return content
