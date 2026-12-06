"""Find each Europe-registry company's ATS, probe its public API, and write the result back.

    python3 scripts/discover_ats.py                 # every unlocked company
    python3 scripts/discover_ats.py --only stripe   # one (or more) slugs
    python3 scripts/discover_ats.py --skip-verified --no-browser

Per company (targets/europe_tech.json, gitignored):
 1. fetch careers_url + extra_urls (plain HTTP, robots.txt respected), plus same-site
    "jobs / open roles" links and ATS iframes one level deep; if no supported ATS shows up,
    a second pass renders the page in Chromium and also scans every network request URL;
 2. match ATS signatures (URLs in HTML, iframes, scripts, XHRs) and extract identifiers;
 3. companies with no page hit: try the registry `hint` and slug guesses on the platforms
    whose APIs are keyed by a slug (Greenhouse/Lever/Ashby/SmartRecruiters/Recruitee/Personio);
 4. probe the API (one request; Workday: at most ONE per tenant, which also yields its
    Europe country facets) and keep the best candidate;
 5. write ats / ids / status / verified_at / jobs / notes / detected - never for `locked` entries.

Status: verified (API returns the company's jobs; identifier seen on its own site, or the
API's company name matches) | unverified (API works, identifier only guessed) |
custom_needed (no supported ATS: unsupported platform or custom site) | failed (site
unreachable and nothing found) | covered (handled by another entry, `covered_by`) |
blocked (set by hand, locked: robots/ToS or bot protection, reason in notes).

Writes a Markdown report to scripts/out/ats_report.md and prints a summary table.
All HTTP goes through scrapers.http.session(): the same platform gates as the scrapers.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib import robotparser
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bs4 import BeautifulSoup  # noqa: E402

from scrapers.ats import ADAPTERS  # noqa: E402
from scrapers.geo import europe_country  # noqa: E402
from scrapers.http import USER_AGENT, session, set_host_limits  # noqa: E402

REGISTRY = ROOT / "targets" / "europe_tech.json"
GUESS_PATHS_OVERRIDE: list[str] = []  # registry "guess_paths", set in main()
OUT = ROOT / "scripts" / "out"
logger = logging.getLogger("discover")

TOKEN = r"[A-Za-z0-9_.%-]+"
SIGNATURES: list[tuple[str, re.Pattern]] = [(ats, re.compile(rx)) for ats, rx in [
    ("greenhouse", rf"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?(?P<board_token>{TOKEN})"),
    ("greenhouse", rf"boards-api(?:\.eu)?\.greenhouse\.io/v1/boards/(?P<board_token>{TOKEN})"),
    ("lever", rf"(?:jobs|api)\.(?P<region>eu\.)?lever\.co/(?:v0/postings/)?(?P<site>{TOKEN})"),
    ("ashby", rf"jobs\.ashbyhq\.com/(?P<org>{TOKEN})"),
    ("ashby", rf"api\.ashbyhq\.com/posting-api/job-board/(?P<org>{TOKEN})"),
    ("smartrecruiters", rf"(?:jobs|careers)\.smartrecruiters\.com/(?P<company_identifier>{TOKEN})"),
    ("smartrecruiters", rf"api\.smartrecruiters\.com/v1/companies/(?P<company_identifier>{TOKEN})"),
    ("workday", r"(?P<host>(?P<tenant>[a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com)/(?:wday/cxs/[a-z0-9-]+/)?(?:[a-z]{2}-[A-Z]{2}/)?(?P<site>[A-Za-z0-9_-]+)"),
    ("oracle", r"(?P<host>[a-z0-9-]+\.fa(?:\.[a-z0-9-]+)?\.oraclecloud\.com)/hcmUI/CandidateExperience/[a-z]{2}(?:-[A-Z]{2})?/sites/(?P<site_number>[A-Za-z0-9_]+)"),
    ("eightfold", r"(?P<host>[a-z0-9-]+(?:\.[a-z0-9-]+)+)/api/pcsx/"),
    ("eightfold", r"(?P<host>[a-z0-9-]+\.eightfold\.ai)"),
    ("recruitee", r"(?P<subdomain>[a-z0-9-]+)\.recruitee\.com"),
    ("personio", r"(?P<subdomain>[a-z0-9-]+)\.jobs\.personio\.(?P<tld>de|com)"),
    ("workable", rf"apply\.workable\.com/(?:api/v\d/(?:widget/)?accounts/)?(?P<account>{TOKEN})"),
    ("teamtailor", r"(?P<subdomain>[a-z0-9-]+)\.teamtailor\.com"),
    # recognised, but no generic adapter (yet)
    ("successfactors", r"(?:career\d*\.successfactors\.(?:com|eu)|rmkcdn\.successfactors\.com|\.jobs2web\.com)"),
    ("avature", r"[a-z0-9-]+\.avature\.net"),
    ("phenom", r"(?:cdn\.phenompeople\.com|phenompeople|\"phApp\"|ph-widget)"),
    ("icims", r"[a-z0-9-]+\.icims\.com"),
    ("taleo", r"[a-z0-9-]+\.taleo\.net"),
    ("jobvite", r"jobs\.jobvite\.com/[a-z0-9-]+"),
    ("beesite", r"beesite"),
    ("join", r"join\.com/companies/[a-z0-9-]+"),
]]
# path segments / subdomains the patterns above can capture that are never identifiers
JUNK = {"embed", "js", "jobs", "job", "v0", "v1", "api", "app", "apps", "assets", "cdn", "www", "static", "scripts",
        "careers", "career", "en", "en-us", "de", "search", "wday", "widget", "accounts", "posting-api", "favicon.ico",
        "job_board", "s", "cx", "help", "support", "login", "blog", "images", "img"}
# icims: the signature finds the classic *.icims.com portals (robots Disallow: /), not the Jibe career-site
# host the adapter reads, so iCIMS entries are configured by hand and locked (like ibm / talentbrew).
# successfactors: same story (career*.successfactors.eu is robots-disallowed; the RMK host has no fixed pattern).
SUPPORTED = set(ADAPTERS) - {"icims", "successfactors", "beesite"}  # signatures carry no ids
EARLY_SITE = re.compile(r"campus|student|graduat|early|universit|intern|junior|young|trainee", re.I)
JOB_LINK = re.compile(r"open (roles|positions)|job (openings|search)|search jobs|all jobs|vacanc|current openings|"
                      r"view (all )?(jobs|roles|openings)|stellenangebote|offene stellen|join us|students|graduates", re.I)
# tried on the company's domain when none of its registry URLs answers 2xx (registry "guess_paths" overrides)
GUESS_PATHS = ["/careers", "/careers/", "/jobs", "/career", "/karriere", "/en/careers", "/company/careers", "/join-us", "/"]
HOME_LINK = re.compile(r"careers?|jobs|karriere|join (us|the team)|work (with|at) us|vacancies", re.I)
SLUG_PLATFORMS = ("greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "personio")
NOISE_WORDS = re.compile(r"\b(trading|capital|group|technologies|technology|securities|financial|labs?|ai|markets|bank(ing)?|"
                         r"international|systems|defence|defense|aerospace|robotics|research|inc|ltd|plc|ag|gmbh|se|the)\b", re.I)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def name_matches(company: str, api: dict) -> bool:
    """Does the API name this company? api = {"name": company-name field, "text": job descriptions}.

    The name field may be abbreviated ("IMC" for "IMC Trading", "Mako" for "Mako Trading");
    free text must contain the full name - "quantum" alone in a description proves nothing.
    """
    words = lambda t: " " + " ".join(re.findall(r"[a-z0-9]+", (t or "").lower())) + " "
    base = company.split(" (")[0].split(" / ")[0]
    full, core = words(base), words(NOISE_WORDS.sub(" ", base))
    name, text = words(api.get("name")), words(api.get("text"))
    if name.strip() and (full in name or name in full or (len(core.strip()) >= 3 and core in name)):
        return True  # whole words only: "Mako" matches "Mako", not "Makomo GmbH"
    return bool(full.strip()) and full in text


# --- page fetching ---------------------------------------------------------------------------
_robots: dict[str, robotparser.RobotFileParser | None] = {}
_dead_hosts: set[str] = set()  # connection failed once: don't pay the retry backoff again per guessed path
_robots_lock = threading.Lock()


def robots_allowed(url: str) -> bool:
    root = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    with _robots_lock:
        if root not in _robots:
            rp = robotparser.RobotFileParser()
            try:
                resp = session().get(root + "/robots.txt", timeout=10)
                rp.parse(resp.text.splitlines() if resp.ok else [])
            except Exception:
                rp.parse([])
            _robots[root] = rp
    return _robots[root].can_fetch(USER_AGENT, url)


def fetch_static(url: str, notes: list[str], link_re: re.Pattern = JOB_LINK) -> list[str]:
    """Texts to scan: final URL, HTML, ATS iframes and 'jobs' links one level deep."""
    host = urlsplit(url).netloc
    if host in _dead_hosts:
        return []
    if not robots_allowed(url):
        notes.append(f"robots.txt disallows {url}")
        return []
    try:
        resp = session().get(url, timeout=20)
    except Exception as exc:
        notes.append(f"fetch failed {url}: {type(exc).__name__}")
        if "Connection" in type(exc).__name__ or "Timeout" in type(exc).__name__:
            _dead_hosts.add(host)
        return []
    texts = [resp.url + " " + url]
    if not resp.ok:
        notes.append(f"HTTP {resp.status_code} {url}")
        return texts
    texts.append(resp.text)
    soup = BeautifulSoup(resp.text, "html.parser")
    follow = []
    for tag in soup.find_all(["iframe", "a"]):
        href = tag.get("src") or tag.get("href")
        if not href or href.startswith(("#", "mailto:", "javascript:")):
            continue
        absolute = urljoin(resp.url, href)
        texts.append(absolute)
        same_site = urlsplit(absolute).netloc.split(".")[-2:] == urlsplit(resp.url).netloc.split(".")[-2:]
        if tag.name == "iframe" or (same_site and link_re.search(tag.get_text(" ", strip=True) or "")):
            follow.append(absolute)
    for link in list(dict.fromkeys(follow))[:4]:
        if link.rstrip("/") == resp.url.rstrip("/") or not robots_allowed(link):
            continue
        try:
            sub = session().get(link, timeout=20)
            texts += [sub.url, sub.text if sub.ok else ""]
        except Exception:
            pass
    return texts


_browser_lock = threading.Lock()
RENDER_TIMEOUT = 90  # s, whole Chromium session incl. launch; Playwright's own timeouts don't cover launch/close


def render_isolated(url: str, notes: list[str], timeout: float = RENDER_TIMEOUT, cmd: list[str] | None = None) -> list[str]:
    """fetch_rendered() in a child process: a hung or crashing Chromium costs at most `timeout`, never the run."""
    cmd = cmd or [sys.executable, str(Path(__file__).resolve()), "--render", url]
    with _browser_lock:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        try:
            out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)  # the whole group: Chromium children too
            proc.communicate()
            notes.append(f"render timed out after {timeout}s: {url}")
            return []
    try:
        if proc.returncode:
            raise ValueError(f"exit {proc.returncode}")
        d = json.loads(out)
        notes += d["notes"]
        return d["texts"]
    except Exception as exc:
        notes.append(f"render crashed {url}: {type(exc).__name__}: {exc}"[:160])
        return []


def fetch_rendered(url: str, notes: list[str]) -> list[str]:
    """Chromium render: page HTML + every request URL (XHRs reveal API-driven boards). Call via render_isolated()."""
    if not robots_allowed(url):
        return []
    from playwright.sync_api import sync_playwright
    seen: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(user_agent=USER_AGENT)
            page.on("request", lambda r: seen.append(r.url))
            try:
                # not "networkidle": pages that keep polling never settle; give XHR boards a few seconds instead
                page.goto(url, wait_until="load", timeout=30000)
                page.wait_for_timeout(5000)
            except Exception as exc:
                notes.append(f"render: {type(exc).__name__}")
            html = ""
            for _ in range(3):  # content() throws while a client-side redirect is still navigating
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=10000)
                    html = page.content()
                    break
                except Exception:
                    page.wait_for_timeout(2000)
            frames = [f.url for f in page.frames]
        finally:
            browser.close()
    return [html, *frames, *seen]


def detect(texts: list[str]) -> list[tuple[str, dict]]:
    found: dict[tuple, tuple[str, dict]] = {}
    for text in texts:
        for ats, rx in SIGNATURES:
            for m in rx.finditer(text or ""):
                ids = {k: v for k, v in m.groupdict().items() if v}
                if any(v.lower() in JUNK for k, v in ids.items() if k not in ("host", "region", "tld")):
                    continue
                if ats == "lever":
                    ids["region"] = "eu" if ids.get("region") else None
                    ids = {k: v for k, v in ids.items() if v}
                if ats == "workday":
                    ids.pop("tenant_", None)
                if ats == "personio":
                    ids["tld"] = ids.get("tld", "de")
                found.setdefault((ats, tuple(sorted(ids.items()))), (ats, ids))
    return list(found.values())


# --- API probes (one request each) -----------------------------------------------------------
_workday_probed: dict[tuple, tuple] = {}
_workday_lock = threading.Lock()


def probe(ats: str, ids: dict) -> tuple[int | None, str | None, dict]:
    """(job count, {"name": company-name field, "text": a few descriptions}, extra ids).
    Raises if the API rejects it."""
    s = session()
    if ats == "greenhouse":
        r = s.get(f"https://boards-api.greenhouse.io/v1/boards/{ids['board_token']}/jobs")
        r.raise_for_status()
        jobs = r.json()["jobs"]
        return len(jobs), {"name": jobs[0].get("company_name") if jobs else None}, {}
    if ats == "lever":
        host = "api.eu.lever.co" if ids.get("region") == "eu" else "api.lever.co"
        r = s.get(f"https://{host}/v0/postings/{ids['site']}", params={"mode": "json", "limit": 100})
        r.raise_for_status()
        jobs = r.json()
        return len(jobs), {"text": " ".join((j.get("descriptionPlain") or "")[:1500] for j in jobs[:5])}, {}
    if ats == "ashby":
        r = s.get(f"https://api.ashbyhq.com/posting-api/job-board/{ids['org']}")
        r.raise_for_status()
        jobs = r.json()["jobs"]
        return len(jobs), {"text": " ".join((j.get("descriptionPlain") or "")[:1500] for j in jobs[:5])}, {}
    if ats == "smartrecruiters":
        r = s.get(f"https://api.smartrecruiters.com/v1/companies/{ids['company_identifier']}/postings", params={"limit": 1})
        r.raise_for_status()
        d = r.json()
        name = ((d.get("content") or [{}])[0].get("company") or {}).get("name")
        return d.get("totalFound", 0), {"name": name}, {}
    if ats == "recruitee":
        r = s.get(f"https://{ids['subdomain']}.recruitee.com/api/offers/")
        r.raise_for_status()
        offers = r.json()["offers"]
        return len(offers), {"name": offers[0].get("company_name") if offers else None}, {}
    if ats == "personio":
        for tld in dict.fromkeys([ids.get("tld", "de"), "de", "com"]):
            r = s.get(f"https://{ids['subdomain']}.jobs.personio.{tld}/xml")
            if r.status_code != 404:
                break
        r.raise_for_status()
        return r.text.count("<position>"), {}, {"tld": tld}
    if ats == "workable":
        r = s.post(f"https://apply.workable.com/api/v3/accounts/{ids['account']}/jobs", json={})
        r.raise_for_status()
        d = r.json()
        return d.get("total", len(d.get("results", []))), {}, {}
    if ats == "teamtailor":
        r = s.get(f"https://{ids['subdomain']}.teamtailor.com/jobs.rss")
        r.raise_for_status()
        return r.text.count("<item>"), {}, {}
    if ats == "oracle":
        r = s.get(f"https://{ids['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
                  params={"onlyData": "true", "finder": f"findReqs;siteNumber={ids['site_number']},limit=1,offset=0"})
        r.raise_for_status()
        return (r.json().get("items") or [{}])[0].get("TotalJobsCount"), {}, {}
    if ats == "eightfold":
        r = s.get(f"https://{ids['host']}/api/pcsx/search",
                  params={"domain": ids["domain"], "query": "", "location": "", "start": 0})
        r.raise_for_status()
        return r.json().get("data", {}).get("count"), {}, {}
    if ats == "workday":
        key = (ids["host"], ids["site"])
        with _workday_lock:  # at most one probe per tenant site, ever, per discovery run
            if key not in _workday_probed:
                try:
                    r = s.post(f"https://{ids['host']}/wday/cxs/{ids['tenant']}/{ids['site']}/jobs",
                               json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""})
                    r.raise_for_status()
                    d = r.json()
                    _workday_probed[key] = ("ok", d.get("total"), europe_facets(d.get("facets") or []))
                except Exception as exc:
                    _workday_probed[key] = ("err", exc, None)
            status, value, facets = _workday_probed[key]
        if status == "err":
            raise value
        extra = {"applied_facets": {facets[0]: facets[1]}} if facets else {}
        return value, {}, extra
    raise ValueError(f"no probe for {ats}")


def is_country(text: str | None) -> bool:
    return bool(text) and bool(europe_country(text)) and "," not in text and len(text.split()) <= 3


def europe_facets(facets: list) -> tuple[str, list[str]] | None:
    """The facet whose values name the most European countries -> (facetParameter, [ids]).

    A value counts only when its descriptor is just the country ("Germany"), not an office address
    that happens to name one ("9 Allee Scheffer, Luxembourg"): capturing a few offices of a
    location facet would silently restrict the feed to them (barclays, T07: Luxembourg only).
    """
    best = None

    def walk(items):
        nonlocal best
        for f in items:
            if not isinstance(f, dict):
                continue
            values = f.get("values") or []
            ids = [v["id"] for v in values if isinstance(v, dict) and v.get("id") and is_country(v.get("descriptor"))]
            if ids and f.get("facetParameter") and (best is None or len(ids) > len(best[1])):
                best = (f["facetParameter"], ids)
            walk([v for v in values if isinstance(v, dict) and v.get("values")])

    walk(facets)
    return best


def slug_guesses(name: str) -> list[str]:
    base = name.split(" (")[0].split(" / ")[0]
    core = NOISE_WORDS.sub(" ", base).strip() or base
    out = [norm(base), norm(core), re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-"),
           re.sub(r"[^a-z0-9]+", "-", core.lower()).strip("-")]
    return [g for g in dict.fromkeys(out) if g and len(g) > 2]


def guess_ids(ats: str, slug: str, name: str) -> dict:
    return {"greenhouse": {"board_token": slug}, "lever": {"site": slug}, "ashby": {"org": slug},
            "smartrecruiters": {"company_identifier": re.sub(r"[^A-Za-z0-9]", "", name.split(" (")[0]) or slug},
            "recruitee": {"subdomain": slug}, "personio": {"subdomain": slug, "tld": "de"}}[ats]


# --- per company -----------------------------------------------------------------------------
def discover(entry: dict, browser: bool) -> dict:
    notes: list[str] = []
    name = entry["name"]
    if entry.get("covered_by"):
        return {"status": "covered", "notes": f"covered by {entry['covered_by']}", "ats": None}

    urls = [u for u in [entry.get("careers_url"), *entry.get("extra_urls", [])] if u]
    texts = [t for u in urls for t in fetch_static(u, notes)]
    reached = any(len(t) > 500 for t in texts)
    if not reached and urls:
        host = urlsplit(urls[0]).netloc
        root = ".".join(host.split(".")[-2:])
        for path in GUESS_PATHS_OVERRIDE or GUESS_PATHS:
            for h in dict.fromkeys([host, f"www.{root}", root]):
                guessed = fetch_static(f"https://{h}{path}", [], HOME_LINK if path == "/" else JOB_LINK)
                if any(len(t) > 500 for t in guessed):
                    texts += guessed
                    reached = True
                    notes.append(f"registry URL failed, used https://{h}{path}")
                    urls.insert(0, f"https://{h}{path}")
                    break
            if reached:
                break
    hits = detect(texts)
    if browser and not any(a in SUPPORTED for a, _ in hits) and urls:
        try:
            rendered = [t for u in urls[:2] for t in render_isolated(u, notes)]
            reached = reached or any(len(t) > 500 for t in rendered)
            hits += [h for h in detect(rendered) if h not in hits]
        except Exception as exc:
            notes.append(f"browser failed: {type(exc).__name__}: {exc}"[:160])

    for ats, ids in hits:
        if ats == "eightfold" and "domain" not in ids:
            m = re.search(r"[?&]domain=([a-z0-9-]+\.[a-z0-9.-]+)", " ".join(texts))
            ids["domain"] = m.group(1) if m else ".".join(urlsplit(urls[0]).netloc.split(".")[-2:])
    # Workday: probe one site per tenant, preferring an early-careers site
    wd = [h for h in hits if h[0] == "workday"]
    if len(wd) > 1:
        by_tenant: dict[str, list] = {}
        for h in wd:
            by_tenant.setdefault(h[1]["host"], []).append(h)
        keep = [sorted(group, key=lambda h: not EARLY_SITE.search(h[1]["site"]))[0] for group in by_tenant.values()]
        notes.append("workday sites seen: " + ", ".join(sorted({h[1]["site"] for h in wd})))
        hits = [h for h in hits if h[0] != "workday"] + keep

    candidates = [(ats, ids, "page") for ats, ids in hits if ats in SUPPORTED]
    unsupported = sorted({ats for ats, _ in hits if ats not in SUPPORTED})
    if entry.get("hint"):
        candidates.append((entry["hint"]["ats"], dict(entry["hint"]["ids"]), "hint"))
    if not candidates:
        for slug in slug_guesses(name):
            candidates += [(ats, guess_ids(ats, slug, name), "guess") for ats in SLUG_PLATFORMS]

    results, probe_errors, unconfirmed = [], [], []
    seen = set()
    for ats, ids, source in candidates:
        key = (ats, json.dumps(ids, sort_keys=True))
        if key in seen:
            continue
        seen.add(key)
        try:
            n, api, extra = probe(ats, ids)
        except Exception as exc:
            if source != "guess":
                notes.append(f"{ats} {ids} probe failed: {type(exc).__name__}: {str(exc)[:80]}")
                code = getattr(getattr(exc, "response", None), "status_code", None)
                if code is None or code == 429 or code >= 500:  # rate limit / outage: the board is still real
                    probe_errors.append((ats, ids, source, f"{type(exc).__name__} {code or ''}".strip()))
            continue
        if source == "guess" and not n:
            continue  # e.g. SmartRecruiters answers 200/totalFound=0 for any unknown company
        # page = seen on the company's own site; hint/guess only count once the API's own text names it
        confirmed = source == "page" or name_matches(name, api)
        if not confirmed and api.get("name"):
            notes.append(f"{ats}:{list(ids.values())[0]} belongs to {api['name']!r}, not this company")
            continue
        if not confirmed and source == "guess":  # e.g. personio "amazon": works, but nothing says it's Amazon
            unconfirmed.append(f"{ats}:{list(ids.values())[0]} ({n} jobs)")
            continue
        results.append({"ats": ats, "ids": {**ids, **extra}, "jobs": n, "confirmed": confirmed,
                        "source": source, "facets": bool(extra)})

    detected = sorted({f"{a}" for a, _ in hits})
    if unconfirmed:
        notes.append("unconfirmed slug guesses (not used): " + ", ".join(unconfirmed))
    if results:
        # biggest confirmed board wins: a page can link a 3-job "talent community" board next to the real one
        ranked = sorted(results, key=lambda r: (not r["confirmed"], -(r["jobs"] or 0), r["source"] != "page"))
        best = ranked[0]
        status = "verified" if best["confirmed"] and (best["jobs"] or best["source"] == "page") else "unverified"
        n = best["jobs"]
        notes.insert(0, f"{best['ats']} via {best['source']}: {n} jobs"
                     + ("; Europe country facets captured" if best["facets"] else "")
                     + ("" if best["ats"] in ADAPTERS else "; adapter not built yet"))
        alt = [{"ats": r["ats"], "ids": r["ids"], "jobs": r["jobs"]} for r in ranked[1:] if r["confirmed"]]
        if alt:
            notes.append("other boards: " + ", ".join(f"{r['ats']}:{list(r['ids'].values())[0]}({r['jobs']})" for r in alt))
        if best["ats"] == "lever" and n == 100:
            n = "100+"  # probe asks for one 100-row page
        return {"status": status, "ats": best["ats"], "ids": best["ids"], "jobs": n, "notes": "; ".join(notes),
                "detected": detected, "alt_boards": alt, **({"verified_at": now()} if status == "verified" else {})}
    if probe_errors:  # detected on the site, but the API wouldn't answer right now (Workday 429s)
        ats, ids, source, err = probe_errors[0]
        return {"status": "unverified", "ats": ats, "ids": ids, "jobs": None, "detected": detected, "alt_boards": [],
                "notes": "; ".join([f"{ats} via {source}, probe failed ({err}) - re-run with --only"] + notes)}
    if unsupported:
        return {"status": "custom_needed", "ats": unsupported[0], "ids": {}, "jobs": None, "detected": detected,
                "notes": "; ".join([f"{', '.join(unsupported)} detected (no generic adapter)"] + notes)}
    if reached:
        return {"status": "custom_needed", "ats": "custom", "ids": {}, "jobs": None, "detected": detected,
                "notes": "; ".join(["no known ATS signature on the careers pages"] + notes)}
    return {"status": "failed", "ats": None, "ids": {}, "jobs": None, "detected": detected,
            "notes": "; ".join(["careers pages unreachable, no API guess matched"] + notes)}


# --- registry + report -----------------------------------------------------------------------
def write_registry(reg: dict) -> None:
    tmp = REGISTRY.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(reg, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(REGISTRY)


def report(companies: list[dict]) -> str:
    rows = [c for c in companies if c.get("status") != "covered"]
    by_status = Counter(c.get("status", "—") for c in rows)
    by_ats = Counter(c.get("ats") or "—" for c in rows if c.get("status") in ("verified", "unverified"))
    out = [f"# ATS discovery report — {now()}", "",
           f"{len(rows)} companies (+{len(companies) - len(rows)} covered by another entry).", "",
           "| status | count |", "|---|---|", *[f"| {k} | {v} |" for k, v in by_status.most_common()], "",
           "| ATS (verified + unverified) | count |", "|---|---|", *[f"| {k} | {v} |" for k, v in by_ats.most_common()], ""]
    statuses = ("verified", "unverified", "custom_needed", "failed")
    out += ["| tier | " + " | ".join(statuses) + " | other |", "|---|" + "---|" * (len(statuses) + 1)]
    for tier in (1, 2, 3):
        n = Counter(c.get("status") for c in rows if c["tier"] == tier)
        out.append(f"| {tier} | " + " | ".join(str(n[s]) for s in statuses) +
                   f" | {sum(n.values()) - sum(n[s] for s in statuses)} |")
    out.append("")
    for tier in (1, 2, 3):
        t = [c for c in rows if c["tier"] == tier]
        ok = [c for c in t if c.get("status") == "verified" and c.get("ats") in ADAPTERS]
        out.append(f"- Tier {tier}: {len(ok)}/{len(t)} verified with a built adapter "
                   f"({100 * len(ok) // max(len(t), 1)}%)")
    t12 = [c for c in rows if c["tier"] <= 2]
    ok12 = [c for c in t12 if c.get("status") == "verified" and c.get("ats") in ADAPTERS]
    out += [f"- **Tier 1+2: {len(ok12)}/{len(t12)} ({100 * len(ok12) // max(len(t12), 1)}%)**", ""]
    small = [c for c in rows if c.get("status") == "verified" and isinstance(c.get("jobs"), int) and c["jobs"] < 5]
    if small:
        out += ["## Check: verified but tiny board (< 5 jobs) — may be a subsidiary / regional board, not the main one", "",
                *[f"- tier {c['tier']} **{c['name']}**: {c['ats']} {', '.join(f'{k}={v}' for k, v in c['ids'].items() if k != 'applied_facets')} — {c['jobs']} jobs"
                  for c in sorted(small, key=lambda c: (c['tier'], c['name']))], ""]
    for title, statuses in (("Needs a custom scraper / adapter", ("custom_needed",)), ("Failed", ("failed",)),
                            ("Unverified (API works, identifier guessed — please confirm)", ("unverified",)),
                            ("Verified, adapter not built yet", ())):
        sel = [c for c in rows if c.get("status") in statuses] if statuses else \
              [c for c in rows if c.get("status") == "verified" and c.get("ats") not in ADAPTERS]
        if not sel:
            continue
        out += [f"## {title}", "", "| tier | company | category | ATS | Munich scraper | notes |", "|---|---|---|---|---|---|"]
        for c in sorted(sel, key=lambda c: (c["tier"], c["name"])):
            out.append(f"| {c['tier']} | {c['name']} | {c['category']} | {c.get('ats') or '—'} | "
                       f"{'yes' if c['slug'] in MUNICH_SLUGS else ''} | {(c.get('notes') or '').replace('|', '/')[:220]} |")
        out.append("")
    out += ["## All companies", "", "| tier | company | status | ATS | identifiers | jobs |", "|---|---|---|---|---|---|"]
    for c in sorted(rows, key=lambda c: (c["tier"], c.get("status", ""), c["name"])):
        ids = ", ".join(f"{k}={v}" for k, v in (c.get("ids") or {}).items() if k != "applied_facets")
        if (c.get("ids") or {}).get("applied_facets"):
            ids += f", facets={sum(len(v) for v in c['ids']['applied_facets'].values())} countries"
        out.append(f"| {c['tier']} | {c['name']} | {c.get('status', '—')} | {c.get('ats') or '—'} | {ids} | {c.get('jobs') if c.get('jobs') is not None else '—'} |")
    return "\n".join(out) + "\n"


MUNICH_SLUGS = {p.stem for p in (ROOT / "scrapers" / "companies").glob("*.py") if p.stem != "__init__"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", nargs="+", help="slugs to (re)discover")
    ap.add_argument("--skip-verified", action="store_true")
    ap.add_argument("--no-browser", action="store_true", help="skip the Chromium fallback")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--render", metavar="URL", help=argparse.SUPPRESS)  # internal: child of render_isolated()
    args = ap.parse_args()
    if args.render:
        notes: list[str] = []
        print(json.dumps({"texts": fetch_rendered(args.render, notes), "notes": notes}))
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("urllib3").setLevel(logging.ERROR)

    reg = json.loads(REGISTRY.read_text())
    set_host_limits(reg.get("host_limits", {}))
    GUESS_PATHS_OVERRIDE[:] = reg.get("guess_paths", [])
    todo = [c for c in reg["companies"] if not c.get("locked")
            and (not args.only or c["slug"] in args.only)
            and not (args.skip_verified and c.get("status") == "verified")]
    logger.info("discovering %d companies (%d locked skipped)", len(todo), sum(bool(c.get("locked")) for c in reg["companies"]))

    write_lock = threading.Lock()

    def one(entry):
        try:
            result = discover(entry, browser=not args.no_browser)
        except Exception as exc:  # one company never aborts the run
            result = {"status": "failed", "notes": f"discovery crashed: {type(exc).__name__}: {exc}"[:300]}
        with write_lock:
            entry.update({k: v for k, v in result.items() if v is not None or k in ("ats", "jobs")})
            entry["discovered_at"] = now()
            write_registry(reg)  # incremental: an interrupted run keeps what it found
        logger.info("%-32s %-13s %s", entry["name"], result.get("status"), result.get("ats") or "")

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(one, todo))

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ats_report.md").write_text(report(reg["companies"]))
    counts = Counter(c.get("status") for c in reg["companies"])
    print("\n" + "  ".join(f"{k}: {v}" for k, v in counts.most_common()))
    print(f"report: {OUT / 'ats_report.md'}")


if __name__ == "__main__":
    main()
