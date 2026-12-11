"""ponytail check for the T35 adapters: run with `python -m test.test_ats_adapters_t35` from the repo root (no network).

Inline, trimmed shapes of the live responses recorded 2026-12-11 (see each adapter's docstring).
"""
from __future__ import annotations

import json

from scrapers import ats
from scrapers.classify import classify
from test.test_ats_adapters import Resp, run


class Page(Resp):
    def __init__(self, text="", status=200, url="https://example.com/list", error=None):
        super().__init__(error=error)
        self.text, self.content, self.status_code, self.url = text, text.encode(), status, url


def demo() -> None:
    # Rolls-Royce: token, then perPage pages until meta.totalPages; seniority/type go into the description
    rr = ats.RollsRoyceJobs("rolls_royce")
    job = lambda n, title, city, country, sen: {"jobRequisitionId": f"JR{n}", "jobTitle": title, "primaryCity": city,
        "primaryCountry": country, "seniorityDesc": sen, "jobTypeDesc": "Permanent", "departmentDesc": "Engineering",
        "postingDate": "2026-12-11T00:00:00.000Z", "applyUrl": f"https://wd.example/{n}", "jobDescription": "<p>Do</p>"}
    ps, calls = run(rr, Resp({"token": "t"}),
                    Resp({"jobs": [job(1, "Werkstudent CAE", "Dahlewitz", "Germany", "External - Intern & Graduate")],
                          "meta": {"totalPages": 2}}),
                    Resp({"jobs": [job(2, "Materials Engineer", "Derby", "United Kingdom", "External - Mid Career and Exec")],
                          "meta": {"totalPages": 2}}), page_size=1)
    assert [c[2] for c in calls[1:]] == [{"page": 1, "perPage": 1}, {"page": 2, "perPage": 1}], calls
    assert [p.external_id for p in ps] == ["JR1", "JR2"] and ps[0].locations == ["Dahlewitz, Germany"]
    assert ps[0].description.startswith("Seniority: External - Intern & Graduate; Type: Permanent\nDo")
    assert [classify(p)["country"] for p in ps] == ["DE", "GB"] and classify(ps[0])["seniority"] == "working_student"

    # HtmlList: regex rows, relative urls, paging stops on a page with nothing new or on a 404, country fallback
    rx = r'<a href="(?P<url>/v/(?P<id>\d+))"><h3>(?P<title>.*?)</h3><span>(?P<location>.*?)</span></a>'
    card = lambda n, t, loc: f'<a href="/v/{n}"><h3>{t}</h3><span>{loc}</span></a>'
    a = ats.HtmlList("diehl", url="https://example.com/list", pattern=rx, params={"d": "3"}, page_param="p",
                     country="Germany")
    ps, calls = run(a, Page(card(1, "Praktikant &amp; IT", "Röthenbach") + card(2, "Engineer", "Paris")),
                    Page(card(3, "Werkstudent", "Lahr")), Page("gone", status=404))
    assert [c[2] for c in calls] == [{"d": "3", "p": 1}, {"d": "3", "p": 2}, {"d": "3", "p": 3}] and not a.incomplete
    assert [p.external_id for p in ps] == ["1", "2", "3"] and ps[0].url == "https://example.com/v/1"
    assert ps[0].title == "Praktikant & IT" and ps[0].locations == ["Röthenbach, Germany"]
    assert ps[1].locations == ["Paris"] and ps[2].locations == ["Lahr, Germany"]  # Paris resolves: no suffix
    ps, _ = run(ats.HtmlList("x", url="https://example.com/list", pattern=rx, page_param="p"),
                Page(card(1, "A", "B")), Page(card(1, "A", "B")))  # page 2 repeats page 1 -> stop
    assert len(ps) == 1
    z = ats.HtmlList("zalando", url="https://example.com/list", pattern=rx, region_prefiltered=True)
    assert z.region_prefiltered and not a.region_prefiltered
    try:
        run(ats.HtmlList("x", url="https://example.com/list", pattern=rx), Page("<html>redesigned</html>"))
        raise AssertionError("a pattern that matches nothing must fail the run")
    except ValueError:
        pass

    # SitemapJobs: job URLs from the sitemap, JobPosting from each page; a page without one is dropped
    ld = lambda title, city: ('<script type="application/ld+json">' + json.dumps({"@type": "JobPosting", "title": title,
        "datePosted": "2026-12-01T10:00:00+01:00", "description": "<p>Stage</p>",
        "jobLocation": {"address": {"addressLocality": city, "addressCountry": "NL"}}}) + "</script>")
    sm = ats.SitemapJobs("abn_amro", sitemap="https://example.com/sitemap.xml", match=r"/vacature/(\d+)/")
    ps, calls = run(sm, Page("<urlset><url><loc>https://example.com/vacature/7909/stage</loc></url>"
                             "<url><loc>https://example.com/blog/1/x</loc></url>"
                             "<url><loc>https://example.com/vacature/8088/x</loc></url></urlset>"),
                    Page(ld("Stage Legal", "Amsterdam")), Page("<html>no ld</html>"))
    assert [c[1] for c in calls] == ["https://example.com/sitemap.xml", "https://example.com/vacature/7909/stage",
                                     "https://example.com/vacature/8088/x"]
    assert [(p.external_id, p.title, p.locations) for p in ps] == [("7909", "Stage Legal", ["Amsterdam, NL"])]
    assert classify(ps[0])["country"] == "NL" and ps[0].posted_at.tzinfo

    # Gem
    ps, calls = run(ats.Gem("questdb", board="questdb-com"), Resp([{"id": "g1", "title": "Core Engineer",
        "absolute_url": "https://jobs.gem.com/questdb-com/g1", "location": {"name": "London, United Kingdom"},
        "departments": [{"name": "Engineering"}], "first_published_at": "2026-09-07T20:33:52.725Z", "content": "<b>Hi</b>"}]))
    assert calls[0][1] == "https://api.gem.com/job_board/v0/questdb-com/job_posts/"
    assert ps[0].locations == ["London, United Kingdom"] and ps[0].department == "Engineering" and ps[0].description == "Hi"

    # D. E. Shaw: __NEXT_DATA__ regular jobs + internships, data as a JSON string or an object
    nd = {"props": {"pageProps": {"regularJobs": [{"id": 1, "displayName": "Systems Engineer", "category": ["Technology"],
          "office": [{"name": "London"}], "data": json.dumps({"jobUrl": "Systems-Engineer-1"})}],
          "internships": [{"id": 2, "displayName": "QR Intern", "office": [{"name": "New York"}],
                           "data": {"jobUrl": "QR-Intern-2"}}]}}}
    ps, _ = run(ats.DeShawCareers("d_e_shaw"),
                Page(f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(nd)}</script>'))
    assert [p.url for p in ps] == ["https://www.deshaw.com/careers/job/Systems-Engineer-1",
                                   "https://www.deshaw.com/careers/job/QR-Intern-2"]
    assert [classify(p)["country"] for p in ps] == ["GB", None] and ps[0].department == "Technology"

    # Phenom: country facet sent server-side, paged by from/size, level/type into the description
    ph = ats.Phenom("allianz", host="careers.example.com", countries=["France", "Germany"])
    row = lambda n: {"jobId": str(n), "title": f"Job {n}", "jobLevel": "Student", "type": "Internship",
                     "multi_location_array": [{"cityCountry": "Munich, Germany"}], "category": "IT",
                     "postedDate": "2026-12-01T11:18:36.000+0000"}
    ps, calls = run(ph, Resp({"refineSearch": {"totalHits": 3, "data": {"jobs": [row(1), row(2)]}}}),
                    Resp({"refineSearch": {"totalHits": 3, "data": {"jobs": [row(3)]}}}), page_size=2)
    assert [c[2]["from"] for c in calls] == [0, 2] and calls[0][2]["selected_fields"] == {"country": ["France", "Germany"]}
    assert ph.region_prefiltered and [p.external_id for p in ps] == ["1", "2", "3"]
    assert ps[0].url == "https://careers.example.com/global/en/job/1" and ps[0].posted_at.tzinfo
    assert ps[0].description.startswith("Level: Student; Type: Internship") and classify(ps[0])["country"] == "DE"

    # Cornerstone: token from csod.context, pages until totalCount, day-first dates in either form
    ctx = '<script>csod.context={"token":"jwt","endpoints":{"cloud":"https://eu.api.example/"},"cultureID":4,' \
          '"cultureName":"de-DE"};</script>'
    req = lambda n, d: {"requisitionId": n, "displayJobTitle": f"Ingenieur {n}", "postingEffectiveDate": d,
                        "locations": [{"city": "Bremen", "country": "DE"}]}
    cs = ats.Cornerstone("ohb", corp="career-acme", site_id=4)
    ps, calls = run(cs, Page(ctx), Resp({"data": {"totalCount": 3, "requisitions": [req(1, "11/12/2026"), req(2, "x")]}}),
                    Resp({"data": {"totalCount": 3, "requisitions": [req(3, "01.12.2026")]}}), page_size=2)
    assert calls[0][1] == "https://career-acme.csod.com/ux/ats/careersite/4/home" and calls[1][1] == \
        "https://eu.api.example/rec-job-search/external/jobs" and [c[2]["pageNumber"] for c in calls[1:]] == [1, 2]
    assert [str(p.posted_at.date()) if p.posted_at else None for p in ps] == ["2026-12-11", None, "2026-12-01"]
    assert ps[0].url == "https://career-acme.csod.com/ux/ats/careersite/4/home/requisition/1?c=career-acme"
    assert classify(ps[0])["country"] == "DE"

    # BrassRing: preload page for tokens, every page via the sorted POST, rows counted (a reqid may repeat)
    pre = {"TotalCount": 3, "SmartSearchJSONValue": json.dumps({"EncryptedSessionValue": "enc",
           "KeywordCustomSolrFields": "JobTitle", "LocationCustomSolrFields": "Location"})}
    listing = Page('<input id="preLoadJSON" type="hidden" value="' + json.dumps(pre).replace('"', "&quot;") + '">'
                   '<input name="__RequestVerificationToken" type="hidden" value="rft1">')
    q = lambda n, t, c: {"Link": f"https://jobs.example.com/{n}", "Questions": [
        {"QuestionName": "reqid", "Value": str(n)}, {"QuestionName": "jobtitle", "Value": t},
        {"QuestionName": "formtext23", "Value": c}, {"QuestionName": "lastupdated", "Value": "11-Dec-2026"}]}
    br = ats.BrassRing("ubs", host="jobs.example.com", partner_id=25008, links=[[5012, 15231]])
    ps, calls = run(br, listing, Resp({"Jobs": {"Job": [q(1, "Analyst", "Switzerland"), q(1, "Analyst", "Switzerland")]}}),
                    Resp({"Jobs": {"Job": [q(2, "Werkstudent", "Germany ")]}}))
    assert [c[2]["pageNumber"] for c in calls[1:]] == [1, 2] and calls[1][2]["encryptedSessionValue"] == "enc"
    assert [p.external_id for p in ps] == ["1", "2"] and not br.incomplete  # 3 rows = TotalCount
    assert [classify(p)["country"] for p in ps] == ["CH", "DE"] and ps[0].posted_at.day == 11

    # TalentBrew: /en/ links, three card layouts, category paths (page after the type segment), page guard
    ing = ('<section data-current-page="1" data-total-pages="1"><a href="/en/job/silesia/staz/3121/111" data-job-id="111">'
           '<h2 class="vacancy-item__title">Sta&#x17C; z Lwem</h2></a><ul><li><span class="job-location"> Poland</span>'
           '</li></ul><a href="/en/job/silesia/staz/3121/111" data-job-id="111" class="btn btn-icon"></a></section>')
    mr = ('<section data-current-page="{n}" data-total-pages="2"><a class="search-results-list__job-link" '
          'href="/en/job/frankfurt/underwriter/3342/{n}22" data-job-id="{n}22">Underwriter {n}</a></h5><ul>'
          '<li class="job-info--location"><i class="icon"></i> <span>Frankfurt am Main, Germany</span> </li>'
          '<li class="job-info--category"><i class="icon"></i> <span>Claims</span></li></ul></section>')
    tb = ats.TalentBrew("munich_re", host="careers.example.com", org_id="3167", lang="en",
                        countries={"Poland": 798544}, paths=["/en/category/it-jobs/3167/32278592/1"])
    ps, calls = run(tb, Page(ing), Page(mr.format(n=1)), Page(mr.format(n=2)))
    assert [c[1] for c in calls] == ["https://careers.example.com/en/location/poland-jobs/3167/798544/2/1",
                                     "https://careers.example.com/en/category/it-jobs/3167/32278592/1/1",
                                     "https://careers.example.com/en/category/it-jobs/3167/32278592/1/2"], calls
    assert [(p.external_id, p.title, p.locations, p.department) for p in ps] == [
        ("111", "Staż z Lwem", ["Poland"], None), ("122", "Underwriter 1", ["Frankfurt am Main, Germany"], "Claims"),
        ("222", "Underwriter 2", ["Frankfurt am Main, Germany"], "Claims")]
    assert not tb.region_prefiltered and not tb.incomplete
    tb = ats.TalentBrew("x", host="careers.example.com", org_id="1", paths=["/en/category/a/1/2/1"])
    ps, _ = run(tb, Page(mr.format(n=1)), Page(mr.format(n=1)))  # page 2 served page 1 -> stop, incomplete
    assert len(ps) == 1 and tb.incomplete

    # Teamtailor: own domain, pages by offset while a page has 100 items
    item = lambda n: (f"<item><title>Job {n}</title><guid>g{n}</guid><link>https://careers.example.com/jobs/{n}</link>"
                      "</item>")
    rss = lambda r: Page('<rss xmlns:tt="https://teamtailor.com/locations"><channel>' + "".join(map(item, r))
                         + "</channel></rss>")
    tt = ats.Teamtailor("tekever", host="careers.example.com")
    ps, calls = run(tt, rss(range(100)), rss(range(95, 125)))
    assert calls == [("GET", "https://careers.example.com/jobs.rss", None),
                     ("GET", "https://careers.example.com/jobs.rss", {"offset": 100})], calls
    assert len(ps) == 125 and ps[0].external_id == "g0"  # overlap merged by guid

    # Beesite on its own API host
    bs = ats.Beesite("commerzbank", api="https://api-jobs.example.com", endpoints=["search"],
                     job_url="https://jobs.example.com/?id={id}")
    ps, calls = run(bs, Resp({"lookup": {"items": [{"id": 46, "label": "Germany"}]}}),
                    Resp({"SearchResult": {"SearchResultCountAll": 1, "SearchResultItems": [{"MatchedObjectDescriptor": {
                        "PositionID": "J1", "PositionTitle": "Werkstudent IT", "PositionURI": "https://jobs.example.com/j1",
                        "PositionLocation": [{"Country": "46", "CityName": "Frankfurt"}]}}]}}))
    assert [c[1] for c in calls] == ["https://api-jobs.example.com/lookup/country/lang/2", "https://api-jobs.example.com/search/"]
    assert ps[0].locations == ["Frankfurt, Germany"] and ps[0].url == "https://jobs.example.com/j1"

    # Eightfold apply/v2 (HSBC): other path, num=10, top-level count/positions, snake_case fields
    ef = ats.Eightfold("hsbc", host="portal.example.com", domain="acme.com", api="apply_v2", locations=["Poland"])
    ps, calls = run(ef, Resp({"count": 1, "positions": [{"id": 9, "ats_job_id": "70699", "name": "Working student",
        "locations": ["Kraków, Poland"], "t_create": 1796986095, "work_location_option": "hybrid",
        "canonicalPositionUrl": "https://portal.example.com/careers/job/9"}]}))
    assert calls[0][1] == "https://portal.example.com/api/apply/v2/jobs" and calls[0][2]["num"] == 10
    assert ps[0].external_id == "70699" and ps[0].url.endswith("/job/9") and ps[0].remote is False and ps[0].posted_at
    print("ok")


if __name__ == "__main__":
    demo()
