"""ponytail check: run with `python -m test.test_discover` from the repo root (no network).

discover_ats.py's pure parts: ATS signature extraction, company-name confirmation, Workday Europe facets.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from discover_ats import detect, europe_facets, name_matches as m  # noqa: E402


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
    print("ok")


if __name__ == "__main__":
    demo()
