"""ponytail check: run with `python -m test.test_discover` from the repo root (no network).

discover_ats.py's pure parts: ATS signature extraction, company-name confirmation, Workday Europe facets.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import time  # noqa: E402

import requests  # noqa: E402

import discover_ats as da  # noqa: E402
from discover_ats import detect, europe_facets, name_matches as m  # noqa: E402

PAGE = "x" * 600  # a reached page with no ATS signature


def run_discover(entry: dict, pages, probe) -> dict:
    """discover() with fetch_static/probe faked; pages(url) -> texts, probe(ats, ids) -> (n, api, extra) or raise."""
    saved = da.fetch_static, da.probe
    da.fetch_static, da.probe = (lambda url, notes, *a: pages(url)), probe
    try:
        return da.discover({"name": "Acme Widgets", "careers_url": "https://acme.example/careers", **entry}, browser=False)
    finally:
        da.fetch_static, da.probe = saved


def http_error(code: int) -> requests.HTTPError:
    resp = requests.Response()
    resp.status_code = code
    return requests.HTTPError(f"{code}", response=resp)


def discovery_fixes() -> None:
    # slug guesses whose API never names the company are dropped
    r = run_discover({}, lambda u: [PAGE], lambda ats, ids: (10, {}, {}))
    assert r["status"] == "custom_needed" and "unconfirmed slug guesses" in r["notes"], r

    # Workday 429 on a board seen on the site -> kept as unverified, not failed
    wd = "https://acme.wd3.myworkdayjobs.com/en-US/External"
    def rate_limited(ats, ids):
        raise http_error(429)
    r = run_discover({}, lambda u: [PAGE, wd], rate_limited)
    assert r["status"] == "unverified" and r["ats"] == "workday" and "429" in r["notes"], r

    # the largest confirmed board wins; the small one is listed as an alternative
    page = [PAGE, "https://boards.greenhouse.io/acmetalent", "https://jobs.lever.co/acme"]
    r = run_discover({}, lambda u: page, lambda ats, ids: ((3 if ats == "greenhouse" else 40), {}, {}))
    assert (r["status"], r["ats"], r["jobs"]) == ("verified", "lever", 40), r
    assert r["alt_boards"] == [{"ats": "greenhouse", "ids": {"board_token": "acmetalent"}, "jobs": 3}], r

    # registry URL dead -> fallback paths on the company's domain are tried
    r = run_discover({"careers_url": "https://acme.example/old-careers"},
                     lambda u: [PAGE, "https://jobs.lever.co/acme"] if u == "https://acme.example/jobs" else [],
                     lambda ats, ids: (7, {}, {}))
    assert r["ats"] == "lever" and "registry URL failed, used https://acme.example/jobs" in r["notes"], r

    # dead host (connection failure) is not fetched again
    calls = []
    class DeadSession:
        def get(self, url, **kw):
            calls.append(url)
            raise requests.ConnectionError("dns")
    saved = da.session, da.robots_allowed
    da.session, da.robots_allowed = (lambda: DeadSession()), (lambda url: True)
    try:
        notes: list[str] = []
        assert da.fetch_static("https://dead.example/careers", notes) == []
        assert da.fetch_static("https://dead.example/jobs", notes) == [] and len(calls) == 1, calls

        # Personio: .de 404 -> .com is tried and remembered in the ids
        class PersonioSession:
            def get(self, url, **kw):
                r = requests.Response()
                r.status_code, r._content = (200, b"<position></position><position></position>") if ".com/" in url else (404, b"")
                return r
        da.session = lambda: PersonioSession()
        assert da.probe("personio", {"subdomain": "acme", "tld": "de"}) == (2, {}, {"tld": "com"})
    finally:
        da.session, da.robots_allowed = saved

    # boards with < 5 jobs are flagged in the report
    rows = [{"tier": 1, "name": "Tiny", "slug": "tiny", "category": "x", "status": "verified", "ats": "lever",
             "ids": {"site": "tiny"}, "jobs": 3},
            {"tier": 1, "name": "Big", "slug": "big", "category": "x", "status": "verified", "ats": "lever",
             "ids": {"site": "big"}, "jobs": 30}]
    rep = da.report(rows)
    flagged = rep.split("tiny board")[1].split("##")[0]
    assert "Tiny" in flagged and "Big" not in flagged, rep
    assert "| 1 | 2 | 0 | 0 | 0 | 0 |" in rep, rep  # per-tier status table

    # browser fallback: hard timeout (kills a hung child fast) and crash-proof
    notes = []
    t0 = time.monotonic()
    assert da.render_isolated("u", notes, timeout=1, cmd=[sys.executable, "-c", "import time; time.sleep(30)"]) == []
    assert time.monotonic() - t0 < 10 and "timed out" in notes[-1], notes
    assert da.render_isolated("u", notes, cmd=[sys.executable, "-c", "raise SystemExit(3)"]) == []
    assert "crashed" in notes[-1] and "exit 3" in notes[-1], notes
    assert da.render_isolated("u", notes, cmd=[sys.executable, "-c", "print('not json')"]) == [] and "crashed" in notes[-1]
    ok = 'import json; print(json.dumps({"texts": ["<html>"], "notes": ["render: TimeoutError"]}))'
    assert da.render_isolated("u", notes, cmd=[sys.executable, "-c", ok]) == ["<html>"] and notes[-1] == "render: TimeoutError"


def demo() -> None:
    hits = detect([
        '<a href="https://boards.greenhouse.io/embed/job_board?for=acme">x</a>',
        "https://job-boards.eu.greenhouse.io/acmeeu/jobs/123",
        "https://jobs.eu.lever.co/acme/123", "https://jobs.lever.co/acmeglobal",
        "https://acme.wd3.myworkdayjobs.com/en-US/Campus/job/x", "https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/External/jobs",
        "https://jobs.ashbyhq.com/acme-ai", "https://acme.fa.em2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs",
        "https://careers.acme.example/api/pcsx/search?domain=acme.com", "https://acme.avature.net/careers",
        "https://boards.greenhouse.io/embed/job_board/js",  # no token -> nothing
    ])
    want = [("greenhouse", {"board_token": "acme"}), ("greenhouse", {"board_token": "acmeeu"}),
            ("lever", {"site": "acme", "region": "eu"}), ("lever", {"site": "acmeglobal"}),
            ("workday", {"host": "acme.wd3.myworkdayjobs.com", "tenant": "acme", "site": "Campus"}),
            ("workday", {"host": "acme.wd3.myworkdayjobs.com", "tenant": "acme", "site": "External"}),
            ("ashby", {"org": "acme-ai"}), ("oracle", {"host": "acme.fa.em2.oraclecloud.com", "site_number": "CX_1"}),
            ("eightfold", {"host": "careers.acme.example"}), ("avature", {})]
    for w in want:
        assert w in hits, (w, hits)
    assert not [h for h in hits if h[0] == "greenhouse" and h[1]["board_token"] in ("embed", "js")], hits

    # hints/guesses only count as verified when the API itself names the company (whole words)
    assert m("IMC Trading", {"name": "IMC"}) and m("Mako Trading", {"name": "Mako"}) and m("Jane Street", {"name": "Jane Street"})
    assert m("Stripe", {"text": "At Stripe, we build ..."}) and not m("Stripe", {"text": "We use Stripes design"})
    assert not m("Quantum Systems", {"text": "We are building quantum computers at Acme Quantum"})
    assert m("Quantum Systems", {"text": "Quantum Systems is a global aerospace company"})
    assert not m("Mako Trading", {"name": "Makomo GmbH"}) and not m("Stripe", {})

    f = europe_facets([{"facetParameter": "locationMainGroup", "values": [{"facetParameter": "locationCountry", "values": [
        {"descriptor": "Germany", "id": "de"}, {"descriptor": "United States of America", "id": "us"},
        {"descriptor": "United Kingdom", "id": "gb"}]}]}, {"facetParameter": "jobFamily", "values": [{"descriptor": "Engineering", "id": "e"}]}])
    assert f == ("locationCountry", ["de", "gb"]), f
    assert europe_facets([{"facetParameter": "locations", "values": [{"descriptor": "9 Allee Scheffer, Luxembourg", "id": "lu"},
        {"descriptor": "Knutsford, Radbroke Hall", "id": "k"}]}]) is None, "office addresses are not country facets"
    discovery_fixes()
    print("ok")


if __name__ == "__main__":
    demo()
