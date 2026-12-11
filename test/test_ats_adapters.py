"""ponytail check: run with `python -m test.test_ats_adapters` from the repo root (no network).

Each adapter parses its recorded (trimmed, anonymised) fixture from test/fixtures/<ats>/,
including pagination; plus partial-failure, page-cap and flag-reset behaviour.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from scrapers import ats

FIX = Path(__file__).resolve().parent / "fixtures"


class Resp:
    def __init__(self, payload=None, error=None):
        self._payload, self._error = payload, error

    def raise_for_status(self):
        if self._error:
            raise self._error

    def json(self):
        return self._payload


class FakeSession:
    """Serves the given responses in order and records (method, url, params/json) per call."""
    def __init__(self, *responses):
        self.responses, self.calls, self.headers = list(responses), [], []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw.get("params") or kw.get("json")))
        self.headers.append(kw.get("headers"))
        return self.responses.pop(0)

    get = lambda self, url, **kw: self.request("GET", url, **kw)


def load(path):
    return Resp(json.loads((FIX / path).read_text()))


def run(adapter, *responses, page_size=None):
    fake = FakeSession(*responses)
    with patch.object(ats, "session", lambda: fake):
        if page_size:
            adapter.page_size = page_size
        postings = adapter.run()
    assert not fake.responses, f"{adapter.ats}: {len(fake.responses)} responses unused"
    return postings, fake.calls


def demo() -> None:
    ps, calls = run(ats.Greenhouse("acme", board_token="acme"), load("greenhouse/jobs.json"))
    assert len(ps) == 3 and all(p.ats == "greenhouse" and p.external_id.isdigit() for p in ps)
    assert calls[0][1] == "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
    assert ps[0].locations and "Amsterdam" in ps[0].locations[0] and ps[0].posted_at.tzinfo
    # work mode in location.name, city in metadata (cloudflare-shaped)
    p, = ats.Greenhouse("acme", board_token="acme").parse([{"id": 1, "title": "Intern", "location": {"name": "Hybrid"},
        "metadata": [{"name": "Cost Center", "value": "5150"}, {"name": "Job Posting Location", "value": ["London, UK"]},
                     {"name": "Office location", "value": None}]}])
    assert p.locations == ["London, UK", "Hybrid"], p.locations

    ps, calls = run(ats.Lever("acme", site="acme", region="eu"), load("lever/page1.json"), load("lever/page2.json"), page_size=2)
    assert len(ps) == 3 and calls[0][1].startswith("https://api.eu.lever.co/") and [c[2]["skip"] for c in calls] == [0, 2]
    assert ps[0].locations and ps[0].posted_at.year >= 2020 and ps[0].remote in (True, False, None)

    ps, _ = run(ats.Ashby("acme", org="acme"), load("ashby/board.json"))
    assert len(ps) == 2, "unlisted Ashby jobs are skipped"
    assert all(p.url.startswith("https://jobs.ashbyhq.com/acme/") for p in ps)

    ps, calls = run(ats.SmartRecruiters("acme", company_identifier="Acme"),
                    load("smartrecruiters/page1.json"), load("smartrecruiters/page2.json"), page_size=2)
    assert len(ps) == 3 and [c[2]["offset"] for c in calls] == [0, 2]
    assert ps[0].locations[0].endswith(", HU") and ps[0].url == f"https://jobs.smartrecruiters.com/Acme/{ps[0].external_id}"

    wd = ats.Workday("acme", host="acme.wd3.myworkdayjobs.com", tenant="acme", site="External",
                     applied_facets={"locationCountry": ["x"]}, search_texts=[""])
    ps, calls = run(wd, load("workday/page1.json"), load("workday/page2.json"), page_size=2)
    assert len(ps) == 3 and [c[2]["offset"] for c in calls] == [0, 2] and calls[0][2]["appliedFacets"] == {"locationCountry": ["x"]}
    assert wd.region_prefiltered and ps[0].external_id.startswith("JR") and ps[0].url.startswith("https://acme.wd3.myworkdayjobs.com/en-US/External/job/")
    assert not ats.Workday("acme", host="h", tenant="t", site="s", applied_facets={"workerSubType": ["i"]}, region_prefiltered=False).region_prefiltered
    assert ats.Workday._posted("Posted Today") and ats.Workday._posted("Posted 30+ Days Ago") is None
    assert (ats.Workday._posted("Posted Today") - ats.Workday._posted("Posted 3 Days Ago")).days == 3

    # a later page failing after retries keeps the earlier pages, flags incomplete; first page failing raises
    boom = Resp(error=RuntimeError("429 retries exhausted"))
    ps, _ = run(wd, load("workday/page1.json"), boom, page_size=2)
    assert len(ps) == 2 and wd.incomplete
    try:
        run(wd, boom)
        raise AssertionError("first-page failure must raise")
    except RuntimeError:
        pass
    ps, _ = run(wd, load("workday/page1.json"), load("workday/page2.json"), page_size=2)
    assert not wd.incomplete, "flags reset on every run"

    # default: early-career search terms, deduped by externalPath across terms
    wd2 = ats.Workday("acme", host="acme.wd3.myworkdayjobs.com", tenant="acme", site="External")
    empty = Resp({"jobPostings": []})
    terms = len(ats.EARLY_CAREER_QUERIES)
    ps, calls = run(wd2, load("workday/page1.json"), load("workday/page2.json"),  # term 1: 2 pages
                    load("workday/page2.json"),                                   # term 2: same job again
                    *[empty] * (terms - 2), page_size=2)
    q = list(ats.EARLY_CAREER_QUERIES)
    assert len(ps) == 3 and [c[2]["searchText"] for c in calls] == [q[0], q[0], *q[1:]]  # term 1 paged twice
    assert not wd2.incomplete

    # request budget: stops after N requests, flags incomplete
    wd3 = ats.Workday("acme", host="acme.wd3.myworkdayjobs.com", tenant="acme", site="External", request_budget=2)
    ps, calls = run(wd3, load("workday/page1.json"), load("workday/page1.json"), page_size=2)
    assert len(calls) == 2 and wd3.incomplete and len(ps) == 2

    orc = ats.OracleRecruiting("acme", host="acme.fa.oraclecloud.com", site_number="CX_1", location_ids=["1", "2"])
    page1 = load("oracle/page1.json")
    ps, calls = run(orc, page1, load("oracle/page2.json"), page1, Resp({"items": [{"requisitionList": []}]}), page_size=2)
    assert len(ps) == 3, "the same requisition from two location queries is merged by Id"
    assert all("sortBy=POSTING_DATES_DESC" in c[2]["finder"] for c in calls), "unstable relevance order otherwise"
    assert ",locationId=2" in calls[2][2]["finder"] and ps[0].url.endswith(f"/sites/CX_1/job/{ps[0].external_id}")

    # incremental: a newest-first page of only known ids ends that listing (not incomplete); empty = full pass
    orc = ats.OracleRecruiting("acme", host="acme.fa.oraclecloud.com", site_number="CX_1")
    orc.known_ids = frozenset(p.external_id for p in orc.parse(page1._payload["items"][0]["requisitionList"]))
    ps, calls = run(orc, page1, page_size=2)
    assert len(calls) == 1 and len(ps) == 2 and orc.early_stopped and not orc.incomplete
    orc.known_ids = frozenset(list(orc.known_ids)[:1])  # one new id on the page: keep paging
    ps, calls = run(orc, page1, load("oracle/page2.json"), page_size=2)
    assert len(calls) == 2 and not orc.early_stopped
    assert ats.Workday.incremental and ats.IbmCareers.incremental and not ats.Greenhouse.incremental

    ef = ats.Eightfold("acme", host="careers.acme.example", domain="acme.com", locations=["United Kingdom", "Ireland"])
    ireland = load("eightfold/page1.json")
    ireland._payload = {"data": {**ireland._payload["data"], "count": 2}}  # same 2 jobs again, complete
    ps, calls = run(ef, load("eightfold/page1.json"), load("eightfold/page2.json"), ireland)
    assert not ef.incomplete
    assert len(ps) == 3 and [c[2]["start"] for c in calls] == [0, 2, 0] and [c[2]["location"] for c in calls][-1] == "Ireland"
    assert ps[0].url.startswith("https://careers.acme.example/careers/job/")

    ps, _ = run(ats.Recruitee("acme", subdomain="acme"), load("recruitee/offers.json"))
    assert len(ps) == 1 and ps[0].locations == ["Amsterdam, NL"] and ps[0].posted_at.year == 2026

    # Personio XML: city-only offices get the registry country; ones naming a country don't
    xml = Resp()
    xml.content = (FIX / "personio/feed.xml").read_bytes()
    ps, calls = run(ats.Personio("acme", subdomain="acme", tld="com", country="Germany"), xml)
    assert calls == [("GET", "https://acme.jobs.personio.com/xml", {"language": "en"})], calls
    assert [p.locations for p in ps] == [["Hamburg, Germany", "Berlin, Germany"], ["Remote, Germany"], ["Paris, France"]]
    assert [p.remote for p in ps] == [None, True, None]
    assert ps[0].url == "https://acme.jobs.personio.com/job/1000001" and ps[0].department == "Logistik"
    assert ps[0].posted_at.isoformat() == "2026-11-23T13:38:05+00:00" and ps[0].description is None
    assert ps[1].title == "Working Student Data Engineering & Analytics (m/f/d)"
    assert ps[1].description == "During this internship you'll build pipelines .", ps[1].description
    from scrapers.classify import classify
    assert [classify(p)["country"] for p in ps] == ["DE", "DE", "FR"]
    p = ats.Personio("acme", subdomain="acme").parse(xml.content)[0]  # no country given: offices as listed, .de
    assert p.locations == ["Hamburg", "Berlin"] and p.url.startswith("https://acme.jobs.personio.de/job/")

    # Workable widget: one row per job x location, merged by shortcode
    ps, calls = run(ats.Workable("acme", account="acme"), load("workable/widget.json"))
    assert calls == [("GET", "https://apply.workable.com/api/v1/widget/accounts/acme", None)], calls
    assert [p.external_id for p in ps] == ["AAAA000001", "AAAA000002", "AAAA000003"]
    assert [p.locations for p in ps] == [["London, GB", "Cardiff, GB"], ["FR"], ["New York, United States"]]
    assert [p.remote for p in ps] == [False, True, False] and [p.department for p in ps] == ["Engineering", None, "Sales"]
    assert ps[0].posted_at.isoformat() == "2026-11-20T00:00:00+00:00" and ps[2].posted_at is None
    assert ps[2].url == "https://apply.workable.com/j/AAAA000003"
    assert [classify(p)["country"] for p in ps] == ["GB", "FR", None]

    # Teamtailor RSS: tt:locations city + country name, remoteStatus "fully" = remote
    rss = Resp()
    rss.content = (FIX / "teamtailor/jobs.rss").read_bytes()
    ps, calls = run(ats.Teamtailor("acme", subdomain="acme"), rss)
    assert calls == [("GET", "https://acme.teamtailor.com/jobs.rss", None)], calls
    assert [p.external_id for p in ps] == [f"00000000-0000-4000-8000-00000000000{i}" for i in (1, 2, 3)]
    assert [p.locations for p in ps] == [["Stockport, United Kingdom", "Göteborg, Sweden"], ["Germany"], ["HQ"]]
    assert [p.remote for p in ps] == [False, True, False] and [p.department for p in ps] == ["Engineering", None, "Sales"]
    assert ps[0].posted_at.isoformat() == "2026-11-30T12:59:39+01:00" and ps[2].posted_at is None
    assert ps[0].description == "Join our graduate scheme & build things.", ps[0].description
    assert ps[1].description is None and ps[0].url.endswith("/jobs/1000001-graduate-software-engineer")
    assert [classify(p)["country"] for p in ps] == ["GB, SE", "DE", None], [classify(p)["country"] for p in ps]

    # IBM careers search: country terms filter, explicit _source, "Multiple Cities" falls back to the country
    ibm = ats.IbmCareers("ibm", countries=["Germany", "United Kingdom", "France"])
    ps, calls = run(ibm, load("ibm/page1.json"))
    method, url, body = calls[0]
    assert (method, url, len(calls)) == ("POST", "https://www-api.ibm.com/search/api/v2", 1), calls
    assert body["post_filter"] == {"terms": {"field_keyword_05": ["Germany", "United Kingdom", "France"]}}
    assert body["_source"] and (body["from"], body["size"]) == (0, 100) and ibm.region_prefiltered
    assert [p.external_id for p in ps] == ["100001", "100002", "aaaa0003"]
    assert [p.remote for p in ps] == [None, True, False] and [p.department for p in ps] == ["Cloud", "Software Engineering", None]
    assert ps[0].posted_at.isoformat() == "2026-12-04T00:00:00+00:00" and ps[2].posted_at is None
    assert [classify(p)["country"] for p in ps] == ["DE", "GB", "FR"] and classify(ps[0])["city"] == "Ehningen"
    assert [classify(p)["seniority"] for p in ps[:2]] == ["working_student", "graduate"]

    # Amazon jobs search: country codes + early-career terms, offset paging, dedup across terms, budget
    amzn = ats.AmazonJobs("amazon", countries=["GBR", "CHE", "FRA"], search_texts=["student", "apprentice"])
    ps, calls = run(amzn, load("amazon/page1.json"), load("amazon/page2.json"), load("amazon/page2.json"), page_size=2)
    assert [(c[2]["base_query"], c[2]["offset"]) for c in calls] == [("student", 0), ("student", 2), ("apprentice", 0)]
    assert calls[0][1] == "https://www.amazon.jobs/en/search.json" and amzn.region_prefiltered and not amzn.incomplete
    assert calls[0][2]["normalized_country_code[]"] == ["GBR", "CHE", "FRA"] and calls[0][2]["result_limit"] == 2
    assert [p.external_id for p in ps] == ["10619824", "10618812", "10610112"]
    assert ps[0].locations == ["Zurich, Switzerland"] and ps[2].locations == ["London, England, GBR"]  # bad JSON -> fallback
    assert ps[0].url == "https://www.amazon.jobs/en/jobs/10619824/junior-mechanical-engineer-rivr"
    assert ps[0].posted_at.isoformat() == "2026-12-03T00:00:00+00:00" and ps[2].posted_at is None
    assert ps[0].department == "Hardware Development" and ps[0].description.startswith("RIVR, an Amazon company")
    assert [classify(p)["country"] for p in ps[:2]] == ["CH", "FR"]
    amzn = ats.AmazonJobs("amazon", countries=["GBR"], search_texts=["a", "b"], request_budget=1)
    ps, calls = run(amzn, load("amazon/page2.json"))
    assert len(calls) == 1 and amzn.incomplete and len(ps) == 1

    # iCIMS Jibe: 1-based pages, primary + additional locations, canonical url (or /jobs/<id>)
    ps, calls = run(ats.Icims("acme", host="careers.example.com"), load("icims/page1.json"), load("icims/page2.json"),
                    page_size=2)
    assert calls == [("GET", "https://careers.example.com/api/jobs", {"page": 1, "limit": 2}),
                     ("GET", "https://careers.example.com/api/jobs", {"page": 2, "limit": 2})], calls
    assert [p.external_id for p in ps] == ["10001", "10002", "10003"]
    assert ps[1].locations == ["Lisbon, Portugal", "Faro, Portugal", "Porto, Portugal"], ps[1].locations
    assert [p.url for p in ps] == ["https://careers.example.com/jobs/10001", "https://careers.example.com/jobs/10002",
                                   "https://careers.example.com/acme/jobs/10003"]
    assert [p.department for p in ps] == ["Interns", "Engineering", "Experienced Professionals"]
    assert ps[0].posted_at.isoformat() == "2026-12-03T22:18:00+00:00" and ps[2].posted_at is None
    assert ps[0].description == "Join our trading team & learn." and ps[1].description is None
    assert [classify(p)["country"] for p in ps] == ["IE", "PT", None]
    assert [classify(p)["seniority"] for p in ps] == ["intern", "graduate", "experienced"]

    # TalentBrew: per-country location pages, data-total-pages, merge across countries, "Multiple locations"
    def page(name):
        r = Resp()
        r.text = (FIX / f"talentbrew/{name}.html").read_text()
        return r
    tb = lambda: ats.TalentBrew("acme", host="careers.example.com", org_id="33099",
                                countries={"United Kingdom": 2635167, "France": 3017382})
    a = tb()
    ps, calls = run(a, page("uk1"), page("uk2"), page("fr1"))
    assert [c[1] for c in calls] == ["https://careers.example.com/location/united-kingdom-jobs/33099/2635167/2/1",
                                     "https://careers.example.com/location/united-kingdom-jobs/33099/2635167/2/2",
                                     "https://careers.example.com/location/france-jobs/33099/3017382/2/1"], calls
    assert [p.external_id for p in ps] == ["900001", "900002", "900003"] and a.region_prefiltered
    assert [p.locations for p in ps] == [["Cambridge, United Kingdom"], ["United Kingdom", "France"],
                                         ["Manchester, United Kingdom"]], [p.locations for p in ps]
    assert ps[1].title == "Verification Engineer & Lead" and ps[0].department == "Software Engineering"
    assert ps[0].url == "https://careers.example.com/job/cambridge/graduate-software-engineer/33099/900001"
    assert [classify(p)["country"] for p in ps] == ["GB", "GB, FR", "GB"] and not a.incomplete
    # a later country failing keeps what was fetched and marks the run incomplete
    a = tb()
    ps, _ = run(a, page("uk1"), page("uk2"), Resp(error=RuntimeError("503")))
    assert len(ps) == 3 and a.incomplete

    # Goldman Sachs higher.gs.com GraphQL: 0-based pages, LOCATION country filter, /roles/<sourceId>
    gs = ats.GoldmanHigher("goldman_sachs", countries=["United Kingdom", "France"])
    ps, calls = run(gs, load("goldman/page1.json"), load("goldman/page2.json"), page_size=2)
    q = [c[2]["variables"]["searchQueryInput"] for c in calls]
    assert [c[1] for c in calls] == ["https://api-higher.gs.com/gateway/api/v1/graphql"] * 2 and gs.region_prefiltered
    assert [x["page"]["pageNumber"] for x in q] == [0, 1] and q[0]["filters"] == [{"filterCategoryType": "LOCATION",
        "filters": [{"filter": "United Kingdom", "subFilters": []}, {"filter": "France", "subFilters": []}]}]
    assert [p.external_id for p in ps] == ["100001", "100002", "100003"]
    assert ps[0].title == "2027 | EMEA | London | Engineering | New Analyst" and ps[0].url == "https://higher.gs.com/roles/100001"
    assert [p.locations for p in ps] == [["London, United Kingdom"], ["Warsaw, Poland", "Frankfurt, Germany"], ["France"]]
    assert [p.department for p in ps] == ["Engineering", None, "Global Banking & Markets"]
    assert [classify(p)["country"] for p in ps] == ["GB", "PL, DE", "FR"]
    assert [classify(p)["seniority"] for p in ps] == ["graduate", "experienced", "intern"]
    assert not ats.GoldmanHigher("goldman_sachs").region_prefiltered

    # Bank of America servlets: rows is the end index; careers + campus merged; additional locations
    ps, calls = run(ats.BofaCareers("bank_of_america"), load("bofa/careers.json"), load("bofa/campus.json"))
    assert [(c[1].rsplit("/", 1)[1], c[2]) for c in calls] == [
        ("jobssearchservlet", {"search": "getAllJobs", "start": 0, "rows": 3000}),
        ("campusjobssearchservlet", {"search": "getAllJobs", "start": 0, "rows": 3000})], calls
    assert [p.external_id for p in ps] == ["26000001", "26000002", "15001"]
    assert ps[0].locations == ["Chester, United Kingdom", "Belfast, United Kingdom", "Dublin, Ireland"], ps[0].locations
    assert ps[2].url == "https://careers.bankofamerica.com/en-us/students/job-detail/15001/emea-global-technology-2027-apprentice-london"
    assert ps[0].posted_at.isoformat() == "2026-12-04T00:00:00+00:00" and ps[1].posted_at is None
    assert ps[2].description == "Join our apprenticeship & learn." and ps[0].description is None
    assert [p.department for p in ps] == ["Global Technology", None, "Global Technology"]
    assert [classify(p)["country"] for p in ps] == ["GB, IE", None, "GB"]
    assert [classify(p)["seniority"] for p in ps] == ["unknown", "unknown", "graduate"]
    # paging: a full page asks for the next window (start = previous end)
    b = ats.BofaCareers("bank_of_america", servlets=["jobssearchservlet"])
    first = json.loads((FIX / "bofa/careers.json").read_text()) | {"totalMatches": 3}
    ps, calls = run(b, Resp(first), Resp({"totalMatches": 3, "jobsList": []}), page_size=2)
    assert [c[2]["start"] for c in calls] == [0, 2] and [c[2]["rows"] for c in calls] == [2, 4] and len(ps) == 2

    # SuccessFactors RMK: tiles (multilocation " • ", postcodes stripped, dates) paged by startrow; table layout
    def html_page(name):
        r = Resp()
        r.text = (FIX / name).read_text()
        return r
    a = ats.SuccessFactors("acme", host="jobs.example.com")
    ps, calls = run(a, html_page("successfactors/tiles1.html"), html_page("successfactors/tiles2.html"))
    assert [(c[1], c[2]) for c in calls] == [("https://jobs.example.com/search/", {"q": "", "startrow": 0}),
                                             ("https://jobs.example.com/search/", {"q": "", "startrow": 2})], calls
    assert [p.external_id for p in ps] == ["1000001", "1000002", "1000003"] and not a.incomplete
    assert [p.locations for p in ps] == [["Ulm, DE", "Taufkirchen, DE"], ["Rotterdam, NL"], ["Paris, FR"]], \
        [p.locations for p in ps]
    assert ps[1].title == "Quality System & Audit Management"
    assert ps[1].url == "https://jobs.example.com/job/Rotterdam-Quality-System-&-Audit-Management-3194/1000002/"
    assert ps[0].posted_at.isoformat() == "2026-12-04T00:00:00+00:00" and ps[2].posted_at is None
    assert [p.department for p in ps] == [None, None, "Research"]
    assert [classify(p)["country"] for p in ps] == ["DE", "NL", "FR"]
    assert [classify(p)["seniority"] for p in ps] == ["working_student", "unknown", "intern"]
    ps, calls = run(ats.SuccessFactors("acme", host="careers.example.com"), html_page("successfactors/table1.html"))
    assert len(calls) == 1 and [p.external_id for p in ps] == ["2000001", "2000002"]
    assert [p.locations for p in ps] == [["Farnborough, England, United Kingdom"], ["Ottawa, Carleton, Canada"]]
    assert [p.department for p in ps] == ["Software Engineering", "Systems Engineering"]
    assert [classify(p)["country"] for p in ps] == ["GB", None]
    # a failing later page keeps the first one
    a = ats.SuccessFactors("acme", host="jobs.example.com")
    ps, _ = run(a, html_page("successfactors/tiles1.html"), Resp(error=RuntimeError("503")))
    assert len(ps) == 2 and a.incomplete
    # German total ("Es werden 1 bis 2 von 2"), a "Results.init(" script must not be read as the total,
    # tiles without a location section: city from the URL slug + ids country
    a = ats.SuccessFactors("knds_deutschland", host="jobs.example.com", country="DE")
    ps, calls = run(a, html_page("successfactors/tiles_noloc_de.html"))
    assert len(calls) == 1 and not a.incomplete
    assert [p.locations for p in ps] == [["Kassel, DE"], ["München, DE"]], [p.locations for p in ps]
    assert ps[0].title == "Werkstudent Entwicklung (m/w/d) EMV" and [classify(p)["country"] for p in ps] == ["DE", "DE"]
    assert ats.SuccessFactors.TOTAL.search("Showing 1 to 25 of 1,481 Jobs").group(1) == "1,481"

    # Rheinmetall: pages overlap server-side, so it re-pages with an equivalent filter until it has `hits` jobs
    a = ats.RheinmetallJobs("rheinmetall")
    ps, calls = run(a, load("rheinmetall/page1.json"), load("rheinmetall/page2.json"),
                    load("rheinmetall/variant_page1.json"))
    assert [c[2]["page"] for c in calls] == [1, 2, 1] and not a.incomplete
    from urllib.parse import unquote
    assert json.loads(unquote(calls[0][2]["filter"])) == {"entryLevel": list(ats.RheinmetallJobs.ENTRY_LEVELS)}
    assert json.loads(unquote(calls[2][2]["filter"]))["workingHours"] == ["Vollzeit", "Teilzeit", "VollzeitTeilzeit"]
    assert [p.external_id for p in ps] == ["955760", "1183157", "1226528", "987899"]
    assert ps[1].locations == ["Neckarsulm, Germany", "Neuss - Werk Niederrhein, Germany"], ps[1].locations
    assert ps[0].url == "https://www.rheinmetall.com/en/job/praktikant___grafikdesigner__m_w_d_/955760"
    assert ps[0].posted_at.isoformat() == "2026-01-26T00:00:00+01:00" and ps[0].department == "IT und Software"
    assert [classify(p)["country"] for p in ps] == ["DE", "DE", "CH", "DE"]
    assert [classify(p)["seniority"] for p in ps[:3]] == ["intern", "working_student", "working_student"], \
        [classify(p)["seniority"] for p in ps]
    # budget: stops (incomplete) instead of paging forever
    a = ats.RheinmetallJobs("rheinmetall", request_budget=2)
    ps, calls = run(a, load("rheinmetall/page1.json"), load("rheinmetall/page2.json"))
    assert len(ps) == 3 and a.incomplete

    # job-shop (Deutsche Börse): /search noscript list, JSON-LD job pages only for non-experienced titles
    a = ats.JobShop("acme", host="careers.example.com")
    ps, calls = run(a, html_page("jobshop/search.html"), html_page("jobshop/job1.html"),
                    Resp(error=RuntimeError("404")))
    base = "https://careers.example.com/jobs/"
    assert [c[1] for c in calls] == ["https://careers.example.com/search",
                                     base + "intern-software-development-f-m-d/aaaaaaaa-0000-4000-8000-000000000001",
                                     base + "student-data-scientist-f-m-d/aaaaaaaa-0000-4000-8000-000000000003"], calls
    assert [p.external_id[-1] for p in ps] == ["1", "2", "3"] and a.incomplete  # job 3's page failed
    assert ps[0].title == "Intern - Software Development & DevOps (f/m/d)"
    assert ps[0].locations == ["Luxembourg, LU", "Prague, CZ"] and ps[1].locations == ps[2].locations == []
    assert ps[0].posted_at.isoformat() == "2026-12-04T00:00:00+00:00" and ps[0].department == "Information Technology"
    assert ps[0].description == "Your area of work Join our DevOps team."
    assert [classify(p)["country"] for p in ps] == ["LU, CZ", None, None]
    assert [classify(p)["seniority"] for p in ps] == ["intern", "experienced", "unknown"]

    # Beesite (Deutsche Bank): country lookup first; search paged by 1-based FirstItem; graduatesearch absolute URLs
    a = ats.Beesite("deutsche_bank", tenant="acme", job_url="https://careers.example.com/#/professional/job/{id}")
    ps, calls = run(a, load("beesite/lookup_country.json"), load("beesite/search1.json"), load("beesite/search2.json"),
                    load("beesite/graduate.json"), page_size=2)
    assert [c[1] for c in calls] == ["https://api-acme.beesite.de/lookup/country/lang/2"] + \
        ["https://api-acme.beesite.de/search/"] * 2 + ["https://api-acme.beesite.de/graduatesearch/"], calls
    assert [json.loads(c[2]["data"])["SearchParameters"]["FirstItem"] for c in calls[1:]] == [1, 3, 1]
    assert [p.external_id for p in ps] == ["70001", "70002", "70003", "76001"] and not a.incomplete
    assert ps[0].title == "Requirements Engineer - Capital Markets & Trading (f/m/x)"
    assert [p.locations for p in ps] == [["Bucharest, Romania"], ["Frankfurt am Main, Germany", "Berlin, Germany"],
                                         ["New York, United States of America"], ["London, United Kingdom"]]
    assert ps[0].url == "https://careers.example.com/#/professional/job/70001"
    assert ps[3].url == "https://db.recsolu.com/external/requisitions/AbCdEf123"
    assert [p.department for p in ps] == [None, "Technology, Data & Innovation", None, "Technology, Data & Innovation"]
    assert ps[0].posted_at.isoformat() == "2026-12-04T00:00:00+00:00" and ps[3].posted_at is None
    assert [classify(p)["country"] for p in ps] == ["RO", "DE", None, "GB"]
    assert [classify(p)["seniority"] for p in ps] == ["unknown", "working_student", "experienced", "intern"]
    # a failing later page keeps what was fetched
    a = ats.Beesite("deutsche_bank", tenant="acme", job_url="x/{id}", endpoints=["search"])
    ps, _ = run(a, load("beesite/lookup_country.json"), load("beesite/search1.json"), Resp(error=RuntimeError("503")),
                page_size=2)
    assert len(ps) == 2 and a.incomplete

    # Société Générale: search page (csrf + API base) -> token -> proxied search pages; en wins over fr duplicates
    a = ats.SgCareers("societe_generale", host="careers.example.com")
    fake = FakeSession(html_page("sgcareers/search.html"), load("sgcareers/token.json"),
                       load("sgcareers/page1.json"), load("sgcareers/page2.json"))
    a.page_size = 3
    with patch.object(ats, "session", lambda: fake):
        ps = a.run()
    site = "https://careers.example.com"
    assert [c[:2] for c in fake.calls] == [("GET", site + "/en/search"), ("GET", site + "/sg-careers-offers/get-token"),
                                           ("POST", site + "/search-proxy.php"), ("POST", site + "/search-proxy.php")]
    assert fake.headers[1]["X-CSRF-Token"] == "csrf-abc"
    assert fake.headers[2] == {"X-Proxy-URL": "https://api.example.com/search/v1/search-profile",
                               "Authorization-API": "Bearer tok-123"}
    assert [(c[2]["query"]["skipFrom"], c[2]["query"]["skipCount"]) for c in fake.calls[2:]] == [(0, 3), (3, 3)]
    assert [p.external_id for p in ps] == ["101", "26000J08", "202"] and not a.incomplete
    assert ps[0].title == "Data Scientist – DataLab Inspection and Audit" and ps[0].url.endswith("-101-en")
    assert ps[0].description == "Contract: Internship\nYou will join the DataLab & Audit team."
    assert ps[0].posted_at.isoformat() == "2026-12-04T13:00:00+00:00" and ps[2].posted_at is None
    assert ps[0].department == "Data" and ps[2].locations == ["Warsaw, Poland"]
    assert [classify(p)["country"] for p in ps] == ["FR", None, "PL"]
    assert [classify(p)["seniority"] for p in ps] == ["intern", "experienced", "graduate"]  # 101/202 via contract
    # a failing later page keeps what was fetched
    ps, _ = run(ats.SgCareers("societe_generale", host="careers.example.com"), html_page("sgcareers/search.html"),
                load("sgcareers/token.json"), load("sgcareers/page1.json"), Resp(error=RuntimeError("503")), page_size=3)
    assert len(ps) == 2

    # Saab: one server-rendered page; ?country=<name> per European option to learn each job's country
    a = ats.SaabCareers("saab")
    ps, calls = run(a, html_page("saab/all.html"), html_page("saab/germany.html"), html_page("saab/sweden.html"))
    assert [c[2] for c in calls] == [None, {"country": "Germany"}, {"country": "Sweden"}], calls  # Australia skipped
    assert [p.external_id for p in ps] == ["werkstudent-software-mwd", "thesis-work-radar-signal-processing",
                                           "summer-jobs-2027"] and not a.incomplete
    assert ps[0].locations == ["Nürnberg, Germany"] and ps[2].locations == ["Multiple Locations, Sweden"]
    assert ps[1].title == "Thesis Work & Radar Signal Processing" and ps[2].department == "Student"
    assert ps[1].url == "https://www.saab.com/career/job-opportunities/thesis-work-radar-signal-processing"
    assert [classify(p)["country"] for p in ps] == ["DE", "SE", "SE"]
    # a country page with fewer rows than its option count -> incomplete
    a = ats.SaabCareers("saab")
    ps, _ = run(a, html_page("saab/all.html"), html_page("saab/germany.html"), html_page("saab/germany.html"))
    assert len(ps) == 2 and a.incomplete

    # BAE Systems jobsearch: FacetWP search page, early-career levels, paged by _paged until pager.total_pages
    a = ats.BaeJobsearch("bae_systems")
    ps, calls = run(a, html_page("bae/page1.html"), html_page("bae/page2.html"))
    assert [c[2]["_paged"] for c in calls] == [1, 2] and not a.incomplete
    assert calls[0][2]["_level_of_experience_checkboxes"].split(",")[:2] == ["graduates", "undergraduates"]
    assert [p.external_id for p in ps] == ["graduate-software-engineer-v06518-11629",
                                           "summer-intern-naval-architect-v06732-12071", "graduate-engineer-v00001-00001"]
    assert ps[1].title == "Summer Intern & Naval Architect" and ps[1].locations == ["Barrow-in-Furness, UK"]
    assert ps[0].url == "https://jobsearch.baesystems.com/job/graduate-software-engineer-v06518-11629"
    assert ps[0].description.startswith("Description Job title")
    assert [classify(p)["country"] for p in ps] == ["GB", "GB", None]
    assert [classify(p)["seniority"] for p in ps] == ["graduate", "intern", "graduate"]
    # second page fails: keeps page 1, incomplete
    a = ats.BaeJobsearch("bae_systems")
    ps, _ = run(a, html_page("bae/page1.html"), Resp(error=RuntimeError("503")))
    assert len(ps) == 2 and a.incomplete

    assert set(ats.ADAPTERS) == {"greenhouse", "lever", "ashby", "smartrecruiters", "workday", "oracle", "eightfold",
                                 "recruitee", "personio", "workable", "teamtailor", "ibm", "icims",
                                 "talentbrew", "goldman", "bofa", "successfactors", "jobshop", "beesite",
                                 "sgcareers", "amazon", "rheinmetall", "saab", "bae", "rollsroyce", "html", "sitemap",
                                 "gem", "deshaw", "phenom", "cornerstone", "brassring"}
    print("ok")


if __name__ == "__main__":
    demo()
