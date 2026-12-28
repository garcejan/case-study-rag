import asyncio

from case_study_rag.answering.limits import RateLimit, Sessions


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_rate_limit_recovers_after_the_window() -> None:
    clock = Clock()
    limit = RateLimit(2, seconds=60, clock=clock)
    assert [limit.allow("a"), limit.allow("a"), limit.allow("a")] == [True, True, False]
    assert limit.allow("b")
    clock.now = 61
    assert limit.allow("a")


def test_forgets_idle_sessions() -> None:
    clock = Clock()
    forgotten: list[str] = []
    sessions = Sessions(forgotten.append, idle_seconds=100, clock=clock)
    sessions.use("old")
    clock.now = 60
    sessions.use("recent")
    clock.now = 101
    sessions.use("new")
    assert forgotten == ["old"]
    assert len(sessions) == 2


def test_forgets_the_oldest_session_when_there_are_too_many() -> None:
    forgotten: list[str] = []
    sessions = Sessions(forgotten.append, most=2)
    for key in ["a", "b", "a", "c"]:  # "a" was used again, so "b" is the oldest
        sessions.use(key)
    assert forgotten == ["b"]


def test_keeps_a_session_that_is_answering() -> None:
    async def run() -> list[str]:
        forgotten: list[str] = []
        sessions = Sessions(forgotten.append, most=1)
        async with sessions.use("busy").lock:
            sessions.use("other")
        return forgotten

    assert asyncio.run(run()) == []
