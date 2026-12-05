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
    counters()
    print("ok")


def counters() -> None:
    """T25: every attempt counted per gate key, 429/5xx and Retry-After seconds included, also when retries run out."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    script = {"/flaky": [429, 429, 200], "/down": [503] * 10}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(script[self.path].pop(0))
            self.send_header("Retry-After", "2")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    http.HOST_LIMITS["0.1"] = (1, 0.0)  # gate_key("127.0.0.1") == "0.1"
    http._gates.clear()
    http.take_stats()
    with patch("urllib3.util.retry.time.sleep"):  # don't actually wait out Retry-After
        assert http.PoliteSession().get(base + "/flaky").status_code == 200
        assert http.take_stats() == {"0.1": {"requests": 3, "http_429": 2, "http_5xx": 0, "retry_after_s": 4}}
        assert http.PoliteSession().get(base + "/down").status_code == 503  # total=4: 5 attempts, last response returned
    assert dict(http.take_stats()["0.1"]) == {"requests": 5, "http_429": 0, "http_5xx": 5, "retry_after_s": 8}
    assert http.take_stats() == {}
    srv.shutdown()


if __name__ == "__main__":
    demo()
