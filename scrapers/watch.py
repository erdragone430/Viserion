"""Page-change watcher for europe_tech companies without a listing API (registry "ats": "watch").

A watcher fetches each of its pages (robots.txt honoured, scrapers.http gate), reduces the page - or the
regions matching an optional CSS `selector` - to normalised text lines and hashes them. The scheduler
keeps the lines per URL (page_watch table) and notifies only the ADDED lines that carry an early-career
or tech keyword (the feed's notify vocabularies in scrapers.classify), so date/cookie-banner churn is
stored but stays silent.
"""
from __future__ import annotations

import hashlib
import logging
import urllib.robotparser
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from config.feeds import FEEDS

from .classify import role_family, seniority
from .http import USER_AGENT, session

logger = logging.getLogger(__name__)

_POLICY = FEEDS["europe_tech"]
EARLY = {k for k, v in _POLICY["seniority_policy"].items() if v == "notify"}
TECH = {k for k, v in _POLICY["role_family_policy"].items() if v == "notify"}
_NOISE_TAGS = ["script", "style", "noscript", "template", "svg", "head", "iframe"]
_robots: dict[str, urllib.robotparser.RobotFileParser] = {}  # per scheme+host, one fetch per process


def normalise(html: str, selector: str | None = None) -> list[str]:
    """Visible text lines, whitespace collapsed, empty lines dropped. A selector matching nothing raises
    (the page was restructured: a failure to look at, not an empty page)."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_NOISE_TAGS):
        tag.decompose()
    regions = soup.select(selector) if selector else [soup.body or soup]
    if not regions:
        raise ValueError(f"selector {selector!r} matched nothing")
    lines = (" ".join(line.split()) for r in regions for line in r.get_text("\n").splitlines())
    return [line for line in lines if line]


def digest(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def relevant(line: str) -> bool:
    return seniority(line) in EARLY or role_family(line) in TECH


def added_lines(old: list[str], new: list[str]) -> list[str]:
    """Lines of `new` not present anywhere in `old` (order kept, dedup): a moved block is not a change."""
    seen = set(old)
    return [line for line in dict.fromkeys(new) if line not in seen]


def robots_allowed(url: str) -> bool:
    """robots.txt verdict for our User-Agent. 401/403 = disallowed, other 4xx = no robots = allowed,
    5xx/network errors raise (the watcher fails this run and retries later)."""
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        resp = session().get(f"{base}/robots.txt")
        if resp.status_code in (401, 403):
            rp.disallow_all = True
        elif resp.status_code >= 500:
            resp.raise_for_status()
        elif resp.status_code >= 400:
            rp.allow_all = True
        else:
            rp.parse(resp.text.splitlines())
        _robots[base] = rp
    return _robots[base].can_fetch(USER_AGENT, url)


def fetch_lines(url: str, selector: str | None = None) -> list[str]:
    if not robots_allowed(url):
        raise PermissionError(f"robots.txt disallows {url}")
    resp = session().get(url)
    resp.raise_for_status()
    return normalise(resp.text, selector)


def load_watchers(registry: dict) -> list[dict]:
    """{"company", "name", "urls", "selector"} per watcher: verified "ats": "watch" entries (ids) and any
    non-blocked entry with a "watch" block (e.g. a programmes page next to a working ATS adapter)."""
    out = []
    for entry in registry.get("companies", []):
        if entry.get("ats") == "watch" and entry.get("status") == "verified":
            cfg = entry.get("ids") or {}
        elif entry.get("watch") and entry.get("status") != "blocked":
            cfg = entry["watch"]
        else:
            continue
        if cfg.get("urls"):
            out.append({"company": entry["slug"], "name": entry.get("name") or entry["slug"],
                        "urls": list(cfg["urls"]), "selector": cfg.get("selector")})
    return out
