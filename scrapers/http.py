"""Shared, polite HTTP client for the Europe feed's ATS adapters.

Munich scrapers keep their plain `requests` calls (unchanged behaviour); new
adapters call `session()` instead, which adds:

* a per-platform gate: at most N requests in flight and a minimum (jittered)
  delay between request starts per *registrable domain* (gate_key), shared
  across worker threads;
* retries with exponential backoff + jitter on 429/5xx, honouring
  Retry-After (capped), for GET and POST (ATS search POSTs are read-only);
* the project's User-Agent and default timeout from targets/base.json.

Verified 2026-12-03:
* Microsoft (Eightfold pcsx) and Airbus (Workday) return intermittent 429s
  *without* a Retry-After header even at ~1 req / 5 s, so exponential
  backoff - not Retry-After - is what recovers there.
* Workday rate-limits per client across tenants: blackrock.wd1 and
  salesforce.wd12 answered, then 10 other tenants on wd1/wd3/wd5 all 429'd
  at ~1 req/s. Hence the gate key is the platform domain (myworkdayjobs.com),
  not the tenant hostname - per-host gating would still burst Workday.
"""
from __future__ import annotations

import random
import threading
import time
from collections import Counter, defaultdict
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from targets.loader import load_target

_gates: dict[str, "_HostGate"] = {}
_local = threading.local()  # per thread: session, current gate key
_gates_lock = threading.Lock()

_base = load_target("base") or {}
USER_AGENT = _base.get("user_agent") or "Mozilla/5.0 (compatible; viserion-job-scraper)"
TIMEOUT = _base.get("timeout_default", 15)

DEFAULT_HOST_CONCURRENCY = 1
DEFAULT_MIN_DELAY_S = 1.0
MAX_RETRY_AFTER_S = 120  # a server asking for more than this is effectively down for this run
# gate_key -> (concurrency, min_delay_s); filled from the Europe registry's "host_limits"
HOST_LIMITS: dict[str, tuple[int, float]] = {
    "myworkdayjobs.com": (1, 6.0),
    "careers.microsoft.com": (1, 4.0),
    "sig.com": (1, 5.0),  # robots.txt crawl-delay: 5 (iCIMS Jibe sites)
    "booking.com": (1, 5.0),
}


def set_host_limits(limits: dict[str, list | tuple]) -> None:
    """Override/add gate limits, e.g. the registry's {"myworkdayjobs.com": [1, 8.0]}. Call before fetching."""
    with _gates_lock:
        for key, (concurrency, min_delay) in limits.items():
            HOST_LIMITS[key] = (int(concurrency), float(min_delay))
            _gates.pop(key, None)


def gate_key(host: str) -> str:
    """Registrable domain, so all tenants of one ATS share a gate (ats.example.co.uk -> example.co.uk).

    ponytail: last-two-labels heuristic + a tiny 2nd-level-TLD list instead of a PSL dependency;
    exact-host overrides in HOST_LIMITS win (careers.microsoft.com vs the rest of microsoft.com).
    """
    host = (host or "").lower()
    if host in HOST_LIMITS:
        return host
    parts = host.split(".")
    for n in (2, 3):
        key = ".".join(parts[-n:])
        if key in HOST_LIMITS:
            return key
    n = 3 if len(parts) >= 3 and ".".join(parts[-2:]) in {"co.uk", "com.au", "co.jp", "com.br"} else 2
    return ".".join(parts[-n:])


class _HostGate:
    def __init__(self, concurrency: int, min_delay: float):
        self._slots = threading.BoundedSemaphore(concurrency)
        self._lock = threading.Lock()
        self._next_start = 0.0
        self.min_delay = min_delay

    def __enter__(self):
        self._slots.acquire()
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_start)
            self._next_start = start + self.min_delay * random.uniform(1.0, 1.3)
        if start > now:
            time.sleep(start - now)

    def __exit__(self, *exc):
        self._slots.release()




def _gate(host: str) -> _HostGate:
    with _gates_lock:
        if host not in _gates:
            _gates[host] = _HostGate(*HOST_LIMITS.get(host, (DEFAULT_HOST_CONCURRENCY, DEFAULT_MIN_DELAY_S)))  # host = gate_key
        return _gates[host]


# gate_key -> Counter(requests, http_429, http_5xx, retry_after_s); every attempt counts, retries included.
# The scheduler drains it per scraper (take_stats) for run_host_stats and the host cool-down.
_stats: defaultdict = defaultdict(Counter)
_stats_lock = threading.Lock()


def _count(**kw) -> None:
    with _stats_lock:
        _stats[getattr(_local, "host", None) or "?"].update(kw)


def take_stats() -> dict[str, Counter]:
    """Counters since the last call, then reset."""
    with _stats_lock:
        out = dict(_stats)
        _stats.clear()
    return out


class _CappedRetry(Retry):
    def get_retry_after(self, response):
        retry_after = super().get_retry_after(response)
        return None if retry_after is None else min(retry_after, MAX_RETRY_AFTER_S)

    def increment(self, method=None, url=None, response=None, error=None, *args, **kwargs):
        # called for every failed attempt (also the last one, which raises MaxRetryError)
        status = getattr(response, "status", None) or 0
        _count(http_429=int(status == 429), http_5xx=int(status >= 500))
        new = super().increment(method, url, response, error, *args, **kwargs)
        _count(requests=1)  # the retry it allows
        return new

    def sleep_for_retry(self, response) -> bool:
        slept = super().sleep_for_retry(response)
        if slept:
            _count(retry_after_s=self.get_retry_after(response))
        return slept


class PoliteSession(requests.Session):
    def __init__(self):
        super().__init__()
        retry = _CappedRetry(
            total=4,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=None,  # retry POST too
            backoff_factor=5,      # 5, 10, 20, 40 s (+ jitter): what un-sticks the header-less 429s
            backoff_jitter=3,
            backoff_max=60,
            respect_retry_after_header=True,
            raise_on_status=False,  # hand back the last response; callers raise_for_status()
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.mount("https://", adapter)
        self.mount("http://", adapter)
        self.headers["User-Agent"] = USER_AGENT

    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", TIMEOUT)
        _local.host = key = gate_key(urlsplit(url).hostname)  # read by the retry counters (same thread)
        _count(requests=1)
        # the gate is held through urllib3's backoff sleeps, so retries also slow that host down
        with _gate(key):
            return super().request(method, url, **kwargs)



def session() -> PoliteSession:
    """One session per worker thread (requests.Session isn't guaranteed thread-safe); gates are shared."""
    if not hasattr(_local, "session"):
        _local.session = PoliteSession()
    return _local.session
