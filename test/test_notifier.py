"""ponytail check: run with `python -m test.test_notifier` from the repo root.

Per-chat throttle, 429 retry_after handling (never silently dropped), digest chunking.
"""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test-token")
os.environ.setdefault("TELEGRAM_CHAT_ID", "111")

from db.session import init_db
from notifier import telegram


class Resp:
    def __init__(self, status, retry_after=None):
        self.status_code = status
        self._retry_after = retry_after

    def json(self):
        if self.status_code == 429:
            return {"ok": False, "parameters": {"retry_after": self._retry_after}}
        return {"ok": True, "result": {"message_id": 1}}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Clock:
    """Fake monotonic clock; sleep() advances it and is recorded."""
    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def sleep(self, s):
        self.sleeps.append(round(s, 2))
        self.now += s


def demo() -> None:
    init_db()
    clock = Clock()
    responses = []
    fake_time = SimpleNamespace(monotonic=lambda: clock.now, sleep=clock.sleep)
    post = patch("notifier.telegram.requests.post", side_effect=lambda *a, **k: responses.pop(0))

    with patch.object(telegram, "time", fake_time), post:
        # per chat: back-to-back sends to chat A wait MIN_INTERVAL_S; chat B is not delayed by A
        responses[:] = [Resp(200)] * 3
        telegram._send("a1", "A")
        telegram._send("b1", "B")
        telegram._send("a2", "A")
        assert clock.sleeps == [telegram.MIN_INTERVAL_S], clock.sleeps

        # 429 -> sleeps exactly retry_after, then succeeds
        clock.sleeps.clear()
        clock.now += 100
        responses[:] = [Resp(429, retry_after=17), Resp(200)]
        telegram._send("c1", "C")
        assert clock.sleeps == [17], clock.sleeps

        # 429 forever -> raises after MAX_429_RETRIES (caller keeps the job pending), never "succeeds" silently
        responses[:] = [Resp(429, retry_after=1)] * (telegram.MAX_429_RETRIES + 1)
        try:
            telegram._send("c2", "C")
            raise AssertionError("exhausted 429 retries must raise")
        except RuntimeError as e:
            assert "429" in str(e)
        assert responses == []

    # digest: every chunk under the limit, every row in exactly one chunk, grouped by company
    rows = [SimpleNamespace(company=f"co{i % 3}", title=f"Software Engineer Intern {i} " + "x" * 80,
                            location="London", url=f"https://jobs.example/{i}?a=1&b=2") for i in range(120)]
    chunks = telegram.digest_chunks(rows, "🗂 <b>120 new</b>")
    assert len(chunks) > 1
    assert all(len(text) <= telegram.MAX_MESSAGE_CHARS for text, _ in chunks), [len(t) for t, _ in chunks]
    assert sorted(id(r) for _, members in chunks for r in members) == sorted(id(r) for r in rows)
    assert "&amp;b=2" in chunks[0][0] and "<b>co0</b>" in chunks[0][0]
    print("ok")


if __name__ == "__main__":
    demo()
