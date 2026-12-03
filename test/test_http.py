"""ponytail check: run with `python -m test.test_http` from the repo root (no network)."""
from __future__ import annotations

import threading
import time
from unittest.mock import patch

from scrapers import http


def demo() -> None:
    assert http.gate_key("ag.wd3.myworkdayjobs.com") == http.gate_key("nvidia.wd5.myworkdayjobs.com") == "myworkdayjobs.com"
    assert http.gate_key("apply.careers.microsoft.com") == "careers.microsoft.com"
    assert http.gate_key("boards-api.greenhouse.io") == "greenhouse.io"
    assert http.gate_key("jobs.example.co.uk") == "example.co.uk"

    # two Workday tenants from two threads: starts are serialised and >= min_delay apart
    http.HOST_LIMITS["myworkdayjobs.com"] = (1, 0.2)
    http._gates.clear()
    starts = []
    with patch("requests.Session.request", side_effect=lambda *a, **k: starts.append(time.monotonic())):
        threads = [threading.Thread(target=lambda u=u: http.session().get(u))
                   for u in ("https://a.wd1.myworkdayjobs.com/x", "https://b.wd5.myworkdayjobs.com/y",
                             "https://c.wd3.myworkdayjobs.com/z")]
        [t.start() for t in threads]
        [t.join() for t in threads]
    starts.sort()
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert len(starts) == 3 and all(g >= 0.2 for g in gaps), gaps

    retry = http.PoliteSession().get_adapter("https://x").max_retries
    assert 429 in retry.status_forcelist and retry.allowed_methods is None  # POST retried too
    print("ok")


if __name__ == "__main__":
    demo()
