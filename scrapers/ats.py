"""Generic ATS adapters for the Europe feed: one class per platform, company values from the registry.

Every adapter:
* fetches through scrapers.http.session() (platform gate, backoff on 429/5xx);
* paginates to completion, stopping at `page_cap` pages with a warning and
  `page_cap_hit = True` (the deactivation guard then skips that run);
* if a page after the first still fails once the HTTP retries are exhausted,
  keeps the pages it already has and sets `incomplete = True` (same guard);
  only a failure with nothing fetched raises, i.e. counts as a scraper failure;
* returns JobPosting with ats / locations / remote / posted_at filled where the
  source provides them, and does NOT location-filter: Europe scoping is the
  feed's classifier (Phase 5), applied after `run()`.

Incremental fetch: adapters with `incremental = True` page a newest-first listing. The
scheduler may set `known_ids` (external_ids returned since the last full attempt); a page whose rows
are all known ends that listing early and sets `early_stopped = True`. Not incomplete: the
scheduler just doesn't count such a run toward deactivation. Empty `known_ids` = full pass.

`region_prefiltered = True` means the request itself was scoped server-side
(e.g. Workday country facets), so a posting whose text location is ambiguous
("3 Locations") is still known to be in scope.

Live verification (2026-12-03) is recorded per class.
"""
from __future__ import annotations

import html
import json
import logging
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree import ElementTree

from .base import BaseScraper, JobPosting
from .classify import seniority
from .geo import europe_country, locate
from .http import session

logger = logging.getLogger(__name__)


def _iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class AtsAdapter(BaseScraper):
    ats: str
    page_cap = 100
    region_prefiltered = False
    incremental = False  # listing is newest first, so known_ids can end paging early

    def __init__(self, company: str, **ids):
        self.company = company
        self.ids = ids
        self.page_cap_hit = False
        self.incomplete = False
        self.early_stopped = False
        self.known_ids: frozenset[str] = frozenset()  # set by the scheduler before each run

    def filter_location(self, postings: list[JobPosting]) -> list[JobPosting]:
        return postings  # Europe scoping happens in the feed classifier, not per adapter

    def run(self) -> list[JobPosting]:
        self.page_cap_hit = self.incomplete = self.early_stopped = False  # instances outlive a run
        return super().run()

    def _json(self, method: str, url: str, **kwargs) -> Any:
        resp = session().request(method, url, **kwargs)
        resp.raise_for_status()
        return resp.json()

    def _partial(self, exc: Exception, fetched: int) -> None:
        """A later page failed for good: keep what we have (raise if that's nothing)."""
        if not fetched:
            raise exc
        self.incomplete = True
        logger.warning("%s/%s: page fetch failed after retries, keeping %d postings fetched so far: %s",
                       self.ats, self.company, fetched, exc)

    def _seen_before(self, batch: list) -> bool:
        """True (and early_stopped) when every row of this newest-first page is already known."""
        if not (self.known_ids and batch) or not all(p.external_id in self.known_ids for p in self.parse(batch)):
            return False
        self.early_stopped = True
        return True

    def _cap(self, page_no: int) -> bool:
        """True (and warn once) when page_no reached the cap."""
        if page_no < self.page_cap:
            return False
        self.page_cap_hit = True
        logger.warning("%s/%s: page cap %d hit, listing truncated", self.ats, self.company, self.page_cap)
        return True

    def _posting(self, **kw) -> JobPosting:
        locations = [loc.strip() for loc in kw.pop("locations", []) if loc and loc.strip()]
        locations = list(dict.fromkeys(locations))  # dedup, keep order
        return JobPosting(company=self.company, ats=self.ats, locations=locations,
                          location="; ".join(locations) or None, **kw)


class Greenhouse(AtsAdapter):
    """ids: board_token.

    Verified 2026-12-03: GET boards-api.greenhouse.io/v1/boards/{token}/jobs - single unpaginated
    response, {"jobs": [...], "meta": {"total"}} (imc 145, stripe 759, andurilindustries 2630).
    EU-hosted boards (absolute_url on job-boards.eu.greenhouse.io, e.g. IMC) are served by this same
    API host; boards-api.eu.greenhouse.io does not resolve. content=true (descriptions) is skipped:
    multi-MB for big boards and only the years-of-experience check would use it.
    Some boards put a work mode in location.name ("Hybrid", "Distributed": cloudflare) and the city
    in a custom metadata field ("Job Posting Location": ["London, UK"]); those values come first.
    """
    ats = "greenhouse"

    def fetch_raw(self) -> Any:
        return self._json("GET", f"https://boards-api.greenhouse.io/v1/boards/{self.ids['board_token']}/jobs")["jobs"]

    def parse(self, raw: Any) -> list[JobPosting]:
        return [self._posting(
            external_id=str(j["id"]),
            title=j.get("title", "").strip(),
            locations=_greenhouse_meta_locations(j) + re.split(r";|\s\|\s", (j.get("location") or {}).get("name") or ""),
            url=j.get("absolute_url"),
            posted_at=_iso(j.get("first_published")),
        ) for j in raw]


def _greenhouse_meta_locations(job: dict) -> list[str]:
    out = []
    for m in job.get("metadata") or []:
        if "location" in (m.get("name") or "").lower():
            v = m.get("value")
            out += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)]
    return out


class Lever(AtsAdapter):
    """ids: site, region ("eu" for api.eu.lever.co; default global).

    Verified 2026-12-03: GET api.lever.co/v0/postings/{site}?mode=json&skip=&limit= returns a bare
    list; palantir 304 postings (5.9 MB unpaged - descriptions are inline - hence limit=100 pages).
    Fields: id, text, categories{location, allLocations, team}, country (ISO-2), workplaceType,
    createdAt (epoch ms), hostedUrl.
    """
    ats = "lever"
    page_size = 100

    def fetch_raw(self) -> Any:
        host = "api.eu.lever.co" if self.ids.get("region") == "eu" else "api.lever.co"
        jobs, page = [], 0
        while not self._cap(page):
            try:
                batch = self._json("GET", f"https://{host}/v0/postings/{self.ids['site']}",
                                   params={"mode": "json", "skip": page * self.page_size, "limit": self.page_size})
            except Exception as exc:
                self._partial(exc, len(jobs))
                break
            jobs.extend(batch)
            if len(batch) < self.page_size:
                break
            page += 1
        return jobs

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for j in raw:
            cat = j.get("categories") or {}
            created = j.get("createdAt")
            out.append(self._posting(
                external_id=j["id"],
                title=j.get("text", "").strip(),
                locations=cat.get("allLocations") or [cat.get("location")],
                url=j.get("hostedUrl"),
                department=cat.get("team"),
                posted_at=datetime.fromtimestamp(created / 1000, tz=timezone.utc) if created else None,
                remote=(j.get("workplaceType") == "remote") if j.get("workplaceType") else None,
                description=(j.get("descriptionPlain") or "")[:2000] or None,
            ))
        return out


class Ashby(AtsAdapter):
    """ids: org.

    Verified 2026-12-03: GET api.ashbyhq.com/posting-api/job-board/{org} - single response
    {"jobs": [...], "apiVersion"} (openai 875, synthesia 21). Fields: id, title, location,
    secondaryLocations[{location}], department, isRemote, workplaceType, publishedAt, jobUrl, isListed.
    """
    ats = "ashby"

    def fetch_raw(self) -> Any:
        return self._json("GET", f"https://api.ashbyhq.com/posting-api/job-board/{self.ids['org']}")["jobs"]

    def parse(self, raw: Any) -> list[JobPosting]:
        return [self._posting(
            external_id=j["id"],
            title=j.get("title", "").strip(),
            locations=[j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []],
            url=j.get("jobUrl"),
            department=j.get("department"),
            posted_at=_iso(j.get("publishedAt")),
            remote=j.get("isRemote"),
            description=(j.get("descriptionPlain") or "")[:2000] or None,
        ) for j in raw if j.get("isListed", True)]


class SmartRecruiters(AtsAdapter):
    """ids: company_identifier.

    Verified 2026-12-03: GET api.smartrecruiters.com/v1/companies/{id}/postings?limit=100&offset=
    -> {totalFound, content[]} (Wise 393, ScalableGmbH 117). location{city, country (ISO-2 lower),
    fullLocation, remote}. Public page resolves from the numeric id (see the Munich adapter).
    """
    ats = "smartrecruiters"
    page_size = 100

    def fetch_raw(self) -> Any:
        url = f"https://api.smartrecruiters.com/v1/companies/{self.ids['company_identifier']}/postings"
        jobs, page = [], 0
        while not self._cap(page):
            try:
                data = self._json("GET", url, params={"limit": self.page_size, "offset": page * self.page_size})
            except Exception as exc:
                self._partial(exc, len(jobs))
                break
            batch = data.get("content", [])
            jobs.extend(batch)
            if len(batch) < self.page_size or len(jobs) >= data.get("totalFound", 0):
                break
            page += 1
        return jobs

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for j in raw:
            loc = j.get("location") or {}
            city, country = loc.get("city"), (loc.get("country") or "").upper()
            out.append(self._posting(
                external_id=str(j["id"]),
                title=j.get("name", "").strip(),
                locations=[", ".join(filter(None, [city, country])) or loc.get("fullLocation")],
                url=f"https://jobs.smartrecruiters.com/{self.ids['company_identifier']}/{j['id']}",
                department=(j.get("department") or {}).get("label") or (j.get("function") or {}).get("label"),
                posted_at=_iso(j.get("releasedDate")),
                remote=loc.get("remote"),
            ))
        return out


_WD_POSTED = re.compile(r"Posted (Today|Yesterday|(\d+) Days? Ago)", re.I)

# Workday listings are huge (Airbus: 2000+, capped) and the platform rate-limits per client across
# tenants, so Europe never pages a full listing: it searches these terms (+ facets) within a budget.
EARLY_CAREER_QUERIES = ("intern", "internship", "graduate", "student", "werkstudent", "praktikum",
                        "placement", "summer analyst")


class Workday(AtsAdapter):
    """ids: host, tenant, site, applied_facets (optional), search_texts (optional, default
    EARLY_CAREER_QUERIES; [""] = whole listing for small tenants), request_budget (default 15),
    region_prefiltered (default: true iff applied_facets; false for non-location facets such as
    barclays' workerSubType Intern/Graduate/Apprentice, so the Europe filter still applies).

    One request per page per search term, results deduped by externalPath across terms; hitting
    request_budget stops and marks the run incomplete (deactivation guard skips it).

    Verified 2026-12-03: POST https://{host}/wday/cxs/{tenant}/{site}/jobs
    {"appliedFacets", "limit": 20, "offset", "searchText"} (Airbus ag.wd3/Airbus, BlackRock
    blackrock.wd1/BlackRock_Professional, Salesforce salesforce.wd12/External_Career_Site).
    * `total` is only populated on offset=0 (see the Munich WorkdayScraper) -> stop on a short page.
    * Rate limit is per client across ALL tenants (see scrapers/http.py) -> gated on myworkdayjobs.com.
    * searchText narrowing is uneven (Airbus, 2026-12-03): "intern" -> total 2000 (capped),
      8/20 page-1 titles early-career (fuzzy match); "graduate" -> 379, 20/20. Hence several
      terms + Europe location facets (found by scripts/discover_ats.py) + a hard request budget.
    * listing rows only carry title, externalPath, locationsText ("Manching" / "3 Locations"),
      postedOn ("Posted Today", "Posted 30+ Days Ago") and bulletFields[0] = requisition id.
    """
    ats = "workday"
    incremental = True  # with or without searchText, newest first (checked live on Airbus 2026-12-05)
    page_size = 20
    request_budget = 15

    @property
    def region_prefiltered(self) -> bool:  # facets given = server already scoped the region
        return bool(self.ids.get("region_prefiltered", bool(self.ids.get("applied_facets"))))

    def fetch_raw(self) -> Any:
        url = f"https://{self.ids['host']}/wday/cxs/{self.ids['tenant']}/{self.ids['site']}/jobs"
        budget = int(self.ids.get("request_budget", self.request_budget))
        jobs: dict[str, dict] = {}
        requests_made = 0
        for term in self.ids.get("search_texts") or EARLY_CAREER_QUERIES:
            page = 0
            while True:
                if requests_made >= budget:
                    self.incomplete = True
                    logger.warning("workday/%s: request budget %d used up, listing incomplete", self.company, budget)
                    return list(jobs.values())
                requests_made += 1
                try:
                    batch = self._json("POST", url, json={
                        "appliedFacets": self.ids.get("applied_facets") or {},
                        "limit": self.page_size,
                        "offset": page * self.page_size,
                        "searchText": term,
                    }).get("jobPostings", [])
                except Exception as exc:
                    self._partial(exc, len(jobs))
                    return list(jobs.values())
                for j in batch:
                    jobs.setdefault(j.get("externalPath") or j.get("title", ""), j)
                if len(batch) < self.page_size or self._seen_before(batch):
                    break
                page += 1
        return list(jobs.values())

    @staticmethod
    def _posted(text: str | None) -> datetime | None:
        m = _WD_POSTED.search(text or "")
        if not m:
            return None  # "30+ Days Ago" is not a date
        days = 0 if m.group(1).lower() == "today" else 1 if m.group(1).lower() == "yesterday" else int(m.group(2))
        return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for j in raw:
            path = j.get("externalPath")
            bullets = j.get("bulletFields") or []
            out.append(self._posting(
                external_id=bullets[0] if bullets else (path or j.get("title", "")),
                title=j.get("title", "").strip(),
                locations=[j.get("locationsText")],
                url=f"https://{self.ids['host']}/en-US/{self.ids['site']}{path}" if path else None,
                posted_at=self._posted(j.get("postedOn")),
            ))
        return out


class OracleRecruiting(AtsAdapter):
    """ids: host, site_number, location_ids (optional list), keyword (optional).

    Verified 2026-12-03 (JPMorgan, jpmc.fa.oraclecloud.com, site CX_1001):
    GET /hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true
        &expand=requisitionList.secondaryLocations
        &finder=findReqs;siteNumber=..,limit=25,offset=..[,locationId=..][,keyword=..]
    -> items[0]{TotalJobsCount, requisitionList[{Id, Title, PostedDate, PrimaryLocation,
    PrimaryLocationCountry, secondaryLocations[{Name, CountryCode}], WorkplaceType}]}.
    One locationId per finder call, so several are fetched in turn and merged by Id.
    The default (relevance) order is NOT stable across offset pages: keyword "summer analyst"
    gave 201 rows but only 197 unique Ids; with sortBy=POSTING_DATES_DESC it was 201/201 twice.
    """
    ats = "oracle"
    incremental = True  # sortBy=POSTING_DATES_DESC
    page_size = 25

    @property
    def region_prefiltered(self) -> bool:
        return bool(self.ids.get("location_ids"))

    def fetch_raw(self) -> Any:
        base = f"https://{self.ids['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
        jobs: dict[str, dict] = {}
        for location_id in self.ids.get("location_ids") or [None]:
            page = 0
            while not self._cap(page):
                finder = (f"findReqs;siteNumber={self.ids['site_number']},limit={self.page_size},"
                          f"offset={page * self.page_size},sortBy=POSTING_DATES_DESC")
                if location_id:
                    finder += f",locationId={location_id}"
                if self.ids.get("keyword"):
                    finder += f",keyword={self.ids['keyword']}"
                try:
                    data = self._json("GET", base, params={
                        "onlyData": "true", "expand": "requisitionList.secondaryLocations", "finder": finder})
                except Exception as exc:
                    self._partial(exc, len(jobs))
                    break
                item = (data.get("items") or [{}])[0]
                batch = item.get("requisitionList") or []
                for j in batch:
                    jobs[j["Id"]] = j
                if len(batch) < self.page_size or self._seen_before(batch):
                    break
                page += 1
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        site = self.ids["site_number"]
        return [self._posting(
            external_id=str(j["Id"]),
            title=(j.get("Title") or "").strip(),
            locations=[j.get("PrimaryLocation")] + [s.get("Name") for s in j.get("secondaryLocations") or []],
            url=f"https://{self.ids['host']}/hcmUI/CandidateExperience/en/sites/{site}/job/{j['Id']}",
            department=j.get("JobFamily"),
            posted_at=_iso(j.get("PostedDate")),
            remote=("remote" in (j.get("WorkplaceType") or "").lower()) or None,
        ) for j in raw]


class Eightfold(AtsAdapter):
    """ids: host, domain, locations (list of location queries), query (optional), api (optional "apply_v2").

    The "pcsx" API the Munich Microsoft/Infineon scrapers use is Eightfold's candidate search.
    Verified 2026-12-03: GET https://{host}/api/pcsx/search?domain=&query=&location=&start=
    -> data{count, positions[{id, atsJobId, name, standardizedLocations, postedTs,
    department, workLocationOption, positionUrl}]}, server-set 10/page (Microsoft UK+intern: 4).
    One location query per call, merged by id.
    api "apply_v2" (2026-12-11, HSBC: pcsx answers 403 "PCSX is not enabled"; robots.txt allows /api/apply):
    GET https://{host}/api/apply/v2/jobs?domain=&query=&location=&start=&num=10 -> {count, positions[{id,
    ats_job_id, name, locations, t_create, department, work_location_option, canonicalPositionUrl}]}.
    """
    ats = "eightfold"

    @property
    def region_prefiltered(self) -> bool:
        return bool(self.ids.get("locations"))

    def fetch_raw(self) -> Any:
        v2 = self.ids.get("api") == "apply_v2"
        url = f"https://{self.ids['host']}/api/{'apply/v2/jobs' if v2 else 'pcsx/search'}"
        jobs: dict[Any, dict] = {}
        for location in self.ids.get("locations") or [""]:
            seen, page = 0, 0
            while not self._cap(page):
                try:
                    params = {"domain": self.ids["domain"], "query": self.ids.get("query", ""),
                              "location": location, "start": seen}
                    data = self._json("GET", url, params={**params, "num": 10} if v2 else params)
                    data = data if v2 else data.get("data", {})
                except Exception as exc:
                    self._partial(exc, len(jobs))
                    break
                batch = data.get("positions", [])
                for j in batch:
                    jobs[j["id"]] = j
                seen += len(batch)
                if not batch or seen >= data.get("count", 0):
                    break
                page += 1
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for j in raw:
            path = j.get("positionUrl") or j.get("canonicalPositionUrl")  # pcsx | apply_v2
            ts = j.get("postedTs") or j.get("t_create")
            option = (j.get("workLocationOption") or j.get("work_location_option") or "").lower()
            out.append(self._posting(
                external_id=str(j.get("atsJobId") or j.get("ats_job_id") or j["id"]),
                title=(j.get("name") or "").strip(),
                locations=j.get("standardizedLocations") or j.get("locations") or [],
                url=f"https://{self.ids['host']}{path}" if path and path.startswith("/") else path,
                department=j.get("department"),
                posted_at=datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None,
                remote=(option == "remote") if option else None,
            ))
        return out


class Recruitee(AtsAdapter):
    """ids: subdomain.

    Verified 2026-12-03 (Polars): GET https://{subdomain}.recruitee.com/api/offers/ -> {"offers": [...]}
    unpaginated; offer{id, title, locations[{city, country_code}], remote, careers_url,
    published_at, department}.
    """
    ats = "recruitee"

    def fetch_raw(self) -> Any:
        return self._json("GET", f"https://{self.ids['subdomain']}.recruitee.com/api/offers/")["offers"]

    def parse(self, raw: Any) -> list[JobPosting]:
        return [self._posting(
            external_id=str(j["id"]),
            title=(j.get("title") or "").strip(),
            locations=[", ".join(filter(None, [loc.get("city"), loc.get("country_code")]))
                       for loc in j.get("locations") or []] or [j.get("location")],
            url=j.get("careers_url"),
            department=j.get("department"),
            posted_at=_iso((j.get("published_at") or "").replace(" UTC", "+00:00").replace(" ", "T", 1)),
            remote=j.get("remote"),
        ) for j in raw]


class Personio(AtsAdapter):
    """ids: subdomain, tld ("de" default, or "com"), optional country (name or ISO-2).

    Verified 2026-12-04: GET {subdomain}.jobs.personio.{tld}/xml?language=en (robots.txt Allow: /;
    1komma5grad: 354 positions, ~550 KB) - one unpaginated <workzag-jobs> document of <position>
    {id, office, additionalOffices/office, department, name, employmentType (intern/working_student/
    trainee/permanent), seniority, createdAt, jobDescriptions}. A board that no longer exists answers
    404 (and robots.txt Disallow: /). Offices are bare city names ("Göttingen", "Remote") with no
    country, so `country` - from the registry, when every office of the board is in one country - is
    appended to offices that don't already name one.
    """
    ats = "personio"

    def fetch_raw(self) -> Any:
        resp = session().get(f"https://{self.ids['subdomain']}.jobs.personio.{self.ids.get('tld', 'de')}/xml",
                             params={"language": "en"})
        resp.raise_for_status()
        return resp.content

    def parse(self, raw: Any) -> list[JobPosting]:
        base = f"https://{self.ids['subdomain']}.jobs.personio.{self.ids.get('tld', 'de')}"
        country = self.ids.get("country")
        out = []
        for p in ElementTree.fromstring(raw).iter("position"):
            offices = [o.text or "" for o in p.iter("office")]  # office + additionalOffices/office
            if country:
                offices = [o if europe_country(o) else f"{o.strip()}, {country}" for o in offices if o.strip()]
            text = " ".join(v.text or "" for v in p.iter("value")) or p.findtext("jobDescriptionCombined") or ""
            text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()
            out.append(self._posting(
                external_id=p.findtext("id").strip(),
                title=(p.findtext("name") or "").strip(),
                locations=offices,
                url=f"{base}/job/{p.findtext('id').strip()}",
                department=(p.findtext("department") or "").strip() or None,
                posted_at=_iso(p.findtext("createdAt")),
                remote=True if any(o.lower().startswith("remote") for o in offices) else None,
                description=text[:2000] or None,
            ))
        return out


class Workable(AtsAdapter):
    """ids: account.

    Verified 2026-12-04 (robots.txt allows /): GET apply.workable.com/api/v1/widget/accounts/{account}
    -> {"name", "jobs": [...]} unpaginated, ONE ROW PER JOB x LOCATION (starling-bank: 92 rows = the 45
    jobs of the paginated v3 API), so rows are merged by shortcode. Row{title, shortcode, telecommuting,
    department, url, published_on "YYYY-MM-DD", locations[{city, countryCode, region}]}. An unknown
    account answers 404 or an empty list.
    """
    ats = "workable"

    def fetch_raw(self) -> Any:
        return self._json("GET", f"https://apply.workable.com/api/v1/widget/accounts/{self.ids['account']}")["jobs"]

    def parse(self, raw: Any) -> list[JobPosting]:
        jobs: dict[str, dict] = {}
        for row in raw:
            job = jobs.setdefault(row["shortcode"], {**row, "locations": []})
            job["locations"] += row.get("locations") or [{"city": row.get("city"), "countryCode": row.get("country")}]
        return [self._posting(
            external_id=code,
            title=(j.get("title") or "").strip(),
            locations=[", ".join(filter(None, [loc.get("city"), loc.get("countryCode")])) for loc in j["locations"]],
            url=j.get("url") or f"https://apply.workable.com/j/{code}",
            department=j.get("department") or None,
            posted_at=_iso(j["published_on"] + "T00:00:00+00:00") if j.get("published_on") else None,
            remote=j.get("telecommuting"),
        ) for code, j in jobs.items()]


class Teamtailor(AtsAdapter):
    """ids: subdomain, or host for a career site on its own domain (careers.tekever.com, same /jobs.rss).

    Verified 2026-12-04 (robots.txt only disallows /app/, /messages/, /jobs/internal/ etc.):
    GET https://{subdomain}.teamtailor.com/jobs.rss -> RSS 2.0 (?page=2 returns the same list; polestar 15 = the
    15 job links of /jobs). 2026-12-11: the feed stops at 100 items (careers.tekever.com: 125 jobs on /jobs);
    ?offset=100 returns the rest, so it pages by offset until a page has < 100 items. item{title, description (HTML), pubDate
    (RFC 822), link, remoteStatus (none/onsite/hybrid/fully), guid (UUID),
    tt:locations/tt:location{tt:name, tt:city, tt:country (full name)}, tt:department}.
    """
    ats = "teamtailor"
    page_size = 100  # the feed's fixed item limit
    NS = "{https://teamtailor.com/locations}"

    def fetch_raw(self) -> Any:
        host = self.ids.get("host") or f"{self.ids['subdomain']}.teamtailor.com"  # custom domain (careers.tekever.com)
        docs, offset = [], 0
        while not self._cap(len(docs)):
            try:
                resp = session().get(f"https://{host}/jobs.rss", params={"offset": offset} if offset else None)
                resp.raise_for_status()
            except Exception as exc:
                self._partial(exc, len(docs))
                break
            docs.append(resp.content)
            items = resp.content.count(b"<item>")
            if items < self.page_size:
                break
            offset += items
        return docs

    def parse(self, raw: Any) -> list[JobPosting]:
        t = self.NS
        out = {}
        items = [i for doc in (raw if isinstance(raw, list) else [raw]) for i in ElementTree.fromstring(doc).iter("item")]
        for item in items:
            locations = [", ".join(filter(None, [(loc.findtext(f"{t}city") or "").strip(),
                                                 (loc.findtext(f"{t}country") or "").strip()]))
                         or loc.findtext(f"{t}name") or "" for loc in item.iter(f"{t}location")]
            status = (item.findtext("remoteStatus") or "").strip()
            text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", item.findtext("description") or ""))).strip()
            pub = item.findtext("pubDate")
            out[item.findtext("guid").strip()] = self._posting(
                external_id=item.findtext("guid").strip(),
                title=(item.findtext("title") or "").strip(),
                locations=locations,
                url=(item.findtext("link") or "").strip() or None,
                department=(item.findtext(f"{t}department") or "").strip() or None,
                posted_at=parsedate_to_datetime(pub) if pub else None,
                remote=(status == "fully") if status else None,
                description=text[:2000] or None,
            )
        return list(out.values())


class IbmCareers(AtsAdapter):
    """ids: countries (list of country names as IBM spells them, e.g. "United Kingdom").

    IBM's own careers search (not a shared ATS). Verified 2026-12-04 (www-api.ibm.com robots allows /):
    POST https://www-api.ibm.com/search/api/v2 {appId "careers", scopes ["careers2"], post_filter, size,
    from, _source (field list REQUIRED: an empty list is a 400, no list returns no _source)}
    -> hits{total{value}, hits[{_source{title, url, dcdate, description (snippet),
    field_keyword_05 country, _08 category, _17 work mode (Remote/Hybrid/""), _18 level
    (Entry Level/Professional/Internship...), _19 "City, CC", field_text_01 job id}}]}.
    4591 jobs worldwide, ~300 in Europe, so a terms filter on the country field + 100/page.
    """
    ats = "ibm"
    incremental = True  # sort dcdate desc
    page_size = 100
    URL = "https://www-api.ibm.com/search/api/v2"
    FIELDS = ["title", "url", "dcdate", "description", "field_keyword_05", "field_keyword_08",
              "field_keyword_17", "field_keyword_18", "field_keyword_19", "field_text_01"]

    @property
    def region_prefiltered(self) -> bool:
        return bool(self.ids.get("countries"))

    def fetch_raw(self) -> Any:
        countries = self.ids.get("countries")
        jobs, page = [], 0
        while not self._cap(page):
            body = {"appId": "careers", "scopes": ["careers2"], "query": {"bool": {"must": []}},
                    "post_filter": {"terms": {"field_keyword_05": countries}} if countries else {"bool": {"must": []}},
                    "size": self.page_size, "from": page * self.page_size, "sort": [{"dcdate": "desc"}],
                    "lang": "zz", "localeSelector": {}, "sm": {"query": "", "lang": "zz"}, "_source": self.FIELDS}
            try:
                hits = self._json("POST", self.URL, json=body)["hits"]
            except Exception as exc:
                self._partial(exc, len(jobs))
                break
            batch = hits.get("hits", [])
            jobs.extend(batch)
            if (len(batch) < self.page_size or len(jobs) >= (hits.get("total") or {}).get("value", 0)
                    or self._seen_before(batch)):
                break
            page += 1
        return jobs

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for hit in raw:
            src = hit.get("_source") or {}
            mode = (src.get("field_keyword_17") or "").strip()
            date = src.get("dcdate")
            out.append(self._posting(
                external_id=str(src.get("field_text_01") or hit["_id"]),
                title=(src.get("title") or "").strip(),
                locations=[src.get("field_keyword_19"), src.get("field_keyword_05")],  # _19 may be "Multiple Cities"
                url=src.get("url"),
                department=src.get("field_keyword_08") or None,
                posted_at=_iso(f"{date}T00:00:00+00:00") if date else None,
                remote=(mode == "Remote") if mode else None,
            ))
        return out


class AmazonJobs(AtsAdapter):
    """ids: countries (ISO-3 codes, e.g. ["GBR", "DEU"]), search_texts (optional, default
    EARLY_CAREER_QUERIES + apprentice/junior), request_budget (optional, default 25).

    Amazon's own careers search (robots.txt only disallows /internal; the Munich amazon scraper
    uses the same endpoint by lat/long). Verified 2026-12-05:
    GET https://www.amazon.jobs/en/search.json?normalized_country_code[]=GBR&...&base_query=intern
        &result_limit=100&offset=0&sort=recent
    -> {hits, jobs[{id_icims, id, title, job_path, posted_date "December  5, 2026", locations [JSON
    strings {normalizedCityName, normalizedCountryName, type ONSITE/...}], normalized_location,
    job_category, description_short}]}. 28 Europe countries: 2747 postings, mostly operations,
    so it searches early-career terms like Workday (intern 252, graduate 288, internship 379, ...).
    sort=recent is only roughly by date (Dec 3, Dec 4, Dec 3 ...), so no incremental early stop.
    """
    ats = "amazon"
    page_size = 100
    request_budget = 25
    URL = "https://www.amazon.jobs/en/search.json"
    QUERIES = EARLY_CAREER_QUERIES + ("apprentice", "junior")

    @property
    def region_prefiltered(self) -> bool:
        return bool(self.ids.get("countries"))

    def fetch_raw(self) -> Any:
        budget = int(self.ids.get("request_budget", self.request_budget))
        jobs: dict[str, dict] = {}
        requests_made = 0
        for term in self.ids.get("search_texts") or self.QUERIES:
            offset = 0
            while True:
                if requests_made >= budget:
                    self.incomplete = True
                    logger.warning("amazon/%s: request budget %d used up, listing incomplete", self.company, budget)
                    return list(jobs.values())
                requests_made += 1
                try:
                    data = self._json("GET", self.URL, params={
                        "normalized_country_code[]": self.ids.get("countries") or [], "base_query": term,
                        "result_limit": self.page_size, "offset": offset, "sort": "recent"})
                except Exception as exc:
                    self._partial(exc, len(jobs))
                    return list(jobs.values())
                batch = data.get("jobs") or []
                for j in batch:
                    jobs.setdefault(str(j.get("id_icims") or j.get("id")), j)
                offset += len(batch)
                if len(batch) < self.page_size or offset >= (data.get("hits") or 0):
                    break
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for j in raw:
            locs = []
            for loc in j.get("locations") or []:
                try:
                    loc = json.loads(loc) if isinstance(loc, str) else loc
                except ValueError:
                    continue
                locs.append(", ".join(filter(None, (loc.get("normalizedCityName"), loc.get("normalizedCountryName")))))
            date = re.sub(r"\s+", " ", j.get("posted_date") or "")
            try:
                posted = datetime.strptime(date, "%B %d, %Y").replace(tzinfo=timezone.utc)
            except ValueError:
                posted = None
            path = j.get("job_path")
            out.append(self._posting(
                external_id=str(j.get("id_icims") or j["id"]),
                title=(j.get("title") or "").strip(),
                locations=locs or [j.get("normalized_location") or j.get("location")],
                url=f"https://www.amazon.jobs{path}" if path else None,
                department=j.get("job_category") or None,
                posted_at=posted,
                description=_text(j.get("description_short"))[:2000] or None,
            ))
        return out


class RheinmetallJobs(AtsAdapter):
    """ids: entry_levels (optional, default ENTRY_LEVELS), request_budget (optional, default 70: 4 variants x 17 pages).

    The JSON the rheinmetall.com Nuxt front end loads for its job search (robots.txt only blocks
    non-en/de job pages; the imprint has no terms on automated access). Verified 2026-12-05:
    GET https://www.rheinmetall.com/api/en/search/job?filter=<encodeURIComponent(JSON)>&page=N (1-based,
    fixed 12 per page; the site URL-encodes the JSON once more, requests does the same)
    -> {elements: {hits, pages, filter[facets, global counts], results[{id "955760_en", url "/en/job/<slug>/955760",
    date "2026-01-26T00:00:00+01:00", title, content (keywords), companyName, occupationalArea,
    entryLevel, countries [["Germany"]], cities [["Bremen"]]}]}}.
    1396 postings (Germany 1089, CH, AT, HU, ES, RO, NL, UK, CA, AU, US ...); the five early-career
    entry levels give 203. Berufsausbildung (vocational apprenticeships, 78) is left out.
    The paging is broken server-side: results have no stable order, so pages overlap (17 pages of the
    203 held 171 distinct jobs; no sort parameter exists). Each (filter, page) answer is repeatable, and an
    equivalent filter (adding all workingHours values, in another order) reorders, so it pages again
    with the next variant until it has `hits` distinct jobs (live: 3 passes, ~50 requests).
    ponytail: brute-force passes; if the budget bites, slice by facet so each query fits one page.
    """
    ats = "rheinmetall"
    page_size = 12
    request_budget = 70
    URL = "https://www.rheinmetall.com/api/en/search/job"
    ENTRY_LEVELS = ("Praktikum", "Werkstudententtigkeit", "Berufseinsteiger", "Abschlussarbeit", "Duales Studium")
    HOURS = ("Vollzeit", "Teilzeit", "VollzeitTeilzeit")

    def fetch_raw(self) -> Any:
        budget = int(self.ids.get("request_budget", self.request_budget))
        levels = list(self.ids.get("entry_levels") or self.ENTRY_LEVELS)
        variants = [{"entryLevel": levels}] + [{"entryLevel": levels, "workingHours": list(self.HOURS[i:] + self.HOURS[:i])}
                                               for i in range(len(self.HOURS))]
        jobs: dict[str, dict] = {}
        requests_made, hits = 0, None
        for flt in variants:
            param = urllib.parse.quote(json.dumps(flt, separators=(",", ":")))
            page = 1
            while True:
                if requests_made >= budget:
                    self.incomplete = True
                    logger.warning("rheinmetall/%s: request budget %d used up with %d of %s jobs, listing incomplete",
                                   self.company, budget, len(jobs), hits)
                    return list(jobs.values())
                requests_made += 1
                try:
                    data = self._json("GET", self.URL, params={"filter": param, "page": page}).get("elements") or {}
                except Exception as exc:
                    self._partial(exc, len(jobs))
                    return list(jobs.values())
                hits = data.get("hits") or 0
                batch = data.get("results") or []
                for j in batch:
                    jobs.setdefault(str(j.get("id")).split("_")[0], j)
                if len(jobs) >= hits:
                    return list(jobs.values())
                if not batch or page >= (data.get("pages") or 0):
                    break
                page += 1
        self.incomplete = True  # every variant paged and still short of hits
        logger.warning("rheinmetall/%s: %d of %s jobs after all passes, listing incomplete", self.company, len(jobs), hits)
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for j in raw:
            # countries[i] goes with cities[i] (a multi-site posting has several cities in one group)
            countries = [(g or [""])[0] for g in j.get("countries") or []]
            locs = [", ".join(filter(None, (city, countries[min(i, len(countries) - 1)] if countries else "")))
                    for i, group in enumerate(j.get("cities") or []) for city in group or []] or countries
            out.append(self._posting(
                external_id=str(j["id"]).split("_")[0],
                title=(j.get("title") or "").strip(),
                locations=locs,
                url=f"https://www.rheinmetall.com{j['url']}" if j.get("url") else None,
                department=j.get("occupationalArea") or None,
                posted_at=_iso(j.get("date")),
                description=" | ".join(filter(None, (j.get("companyName"), j.get("entryLevel"), j.get("content"))))
                or None,
            ))
        return out


def _text(html_fragment: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html_fragment or ""))).strip()


class Icims(AtsAdapter):
    """ids: host (the iCIMS career site, e.g. "careers.example.com").

    iCIMS "Jibe" career sites (the public front end of iCIMS boards; the classic *.icims.com portals
    disallow all crawling in robots.txt). Verified 2026-12-04 (robots.txt Allow: /, crawl-delay 5):
    GET https://{host}/api/jobs?page=N&limit=100 (1-based) -> {totalCount, jobs[{data{req_id, title,
    description (HTML), city, state, country (name), additional_locations[{city, country}],
    multipleLocations, categories[{name}], posted_date "2026-12-03T22:18:00+0000", meta_data{canonical_url}}}]}.
    Live: careers.sig.com 269, jobs.booking.com 120 (worldwide; Europe scoping is the classifier's).
    """
    ats = "icims"
    page_size = 100

    def fetch_raw(self) -> Any:
        jobs, page = [], 1
        while not self._cap(page - 1):
            try:
                data = self._json("GET", f"https://{self.ids['host']}/api/jobs",
                                  params={"page": page, "limit": self.page_size})
            except Exception as exc:
                self._partial(exc, len(jobs))
                break
            batch = [j["data"] for j in data.get("jobs") or []]
            jobs.extend(batch)
            if len(batch) < self.page_size or len(jobs) >= (data.get("totalCount") or 0):
                break
            page += 1
        return jobs

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for d in raw:
            places = [d] + (d.get("additional_locations") or [])
            text = _text(d.get("description"))
            out.append(self._posting(
                external_id=str(d["req_id"]),
                title=(d.get("title") or "").strip(),
                locations=[", ".join(filter(None, [p.get("city") or p.get("state"), p.get("country")]))
                           for p in places],
                url=((d.get("meta_data") or {}).get("canonical_url") or "").split("?")[0]
                or f"https://{self.ids['host']}/jobs/{d['req_id']}",
                department=((d.get("categories") or [{}])[0].get("name") or d.get("department") or "").strip() or None,
                posted_at=_iso(d.get("posted_date")),
                description=text[:2000] or None,
            ))
        return out


class TalentBrew(AtsAdapter):
    """ids: host, org_id, countries ({country name: GeoNames id}, as in the site's /location/ sitemap URLs),
    paths (optional: other listing paths from the sitemap, as listed there, e.g. the category page
    "/en/category/information-technology-jobs/3167/32278592/1"), lang (optional URL prefix, "en").

    Radancy TalentBrew career sites. robots.txt disallows /search-jobs/ (the search and its AJAX), so this
    walks the server-rendered listing pages the sitemap lists instead:
    GET https://{host}[/{lang}]/location/{country-slug}-jobs/{org_id}/{geonames_id}/2/{page} (15-30 cards per
    page, data-total-pages on the results section), and GET https://{host}{path}/{page} for `paths`.
    Card: <a href="[/en]/job/..." data-job-id>title</a>, then an element whose class names the location
    ("City, Country" | "Multiple locations") and optionally one naming the category. No dates.
    A job listed on several pages is merged; "Multiple locations" becomes the page's country.
    Verified 2026-12-04 on careers.arm.com (org 33099; UK 102 jobs = 7 pages).
    2026-12-11: careers.ing.com (org 2618, lang en, 13 European countries) and careers.munichre.com (org 3167,
    category paths: its Germany listing is 97 pages, 1106 of them self-employed ERGO sales jobs, so the
    category pages without that one are walked instead). Three card layouts, one parser.
    ponytail: countries/paths are fixed in the registry; a new country or category is missed until added.
    """
    ats = "talentbrew"
    ANCHOR = re.compile(r'<a\b[^>]*href="((?:/[a-z]{2}(?:-[a-z]{2})?)?/job/[^"]+)"[^>]*data-job-id="(\d+)"[^>]*>(.*?)</a>',
                        re.S)
    FIELD = r'class="[^"]*%s[^"]*"[^>]*>(.*?)</(?:span|li|div)>'

    @property
    def region_prefiltered(self) -> bool:  # country pages only; category pages span the world
        return not self.ids.get("paths")

    def fetch_raw(self) -> Any:
        host, org = self.ids["host"], self.ids["org_id"]
        prefix = f"/{self.ids['lang']}" if self.ids.get("lang") else ""
        listings = [(f"{prefix}/location/{re.sub(r'[^a-z0-9]+', '-', c.lower()).strip('-')}-jobs/{org}/{geo}/2", c)
                    for c, geo in (self.ids.get("countries") or {}).items()]
        listings += [(path.rstrip("/"), None) for path in self.ids.get("paths") or []]
        pages, requests = [], 0
        for path, country in listings:
            page, total = 1, 1
            while page <= total:
                if self._cap(requests):
                    return pages
                try:
                    resp = session().get(f"https://{host}{path}/{page}")
                    resp.raise_for_status()
                except Exception as exc:
                    self._partial(exc, len(pages))
                    break  # next listing
                requests += 1
                current = re.search(r'data-current-page="(\d+)"', resp.text)
                if current and int(current.group(1)) != page:
                    self.incomplete = True
                    logger.warning("talentbrew/%s: %s page %d served page %s", self.company, path, page, current.group(1))
                    break
                pages.append((country, resp.text))
                m = re.search(r'data-total-pages="(\d+)"', resp.text)
                total = int(m.group(1)) if m else 1
                page += 1
        return pages

    def parse(self, raw: Any) -> list[JobPosting]:
        jobs: dict[str, dict] = {}
        for country, page in raw:
            cards = list(self.ANCHOR.finditer(page))
            for i, card in enumerate(cards):
                href, job_id, title = card.groups()
                title = _text(title)
                if not title:  # icon/button link to the same job
                    continue
                rest = page[card.end():cards[i + 1].start() if i + 1 < len(cards) else card.end() + 3000]
                loc = re.search(self.FIELD % "location", rest, re.S)
                cat = re.search(self.FIELD % "category", rest, re.S)
                loc = _text(loc.group(1)) if loc else ""
                job = jobs.setdefault(job_id, {"title": title, "url": f"https://{self.ids['host']}{href}",
                                               "department": _text(cat.group(1)) if cat else None, "locations": []})
                job["locations"].append(loc if loc and loc.lower() != "multiple locations" else country)
        return [self._posting(external_id=job_id, title=j["title"], locations=j["locations"], url=j["url"],
                              department=j["department"] or None) for job_id, j in jobs.items()]


class GoldmanHigher(AtsAdapter):
    """ids: countries (optional list of country names as the site spells them, e.g. "United Kingdom").

    Goldman Sachs' own careers site higher.gs.com (registry said "avature": that is only their sandbox/
    referral domain, not the public board). higher.gs.com robots allows only /roles/ (the role pages we
    link to); the API host has no robots.txt (404 = allowed). Verified 2026-12-04:
    POST https://api-higher.gs.com/gateway/api/v1/graphql roleSearch(searchQueryInput{page{pageSize,
    pageNumber (0-based)}, experiences [CAMPUS, EARLY_CAREER, PROFESSIONAL], filters [{filterCategoryType
    LOCATION, filters [{filter: country}]}], searchTerm}) -> {totalCount, items[{jobTitle, division,
    locations[{city, state, country}], externalSource{sourceId}}]}. 939 roles worldwide, 139 for UK+DE.
    No usable posting date (campus startDate is the index time), so posted_at stays empty.
    """
    ats = "goldman"
    page_size = 100
    URL = "https://api-higher.gs.com/gateway/api/v1/graphql"
    QUERY = ("query GetRoles($searchQueryInput: RoleSearchQueryInput!) { roleSearch(searchQueryInput: "
             "$searchQueryInput) { totalCount items { jobTitle division locations { city country } "
             "externalSource { sourceId } } } }")

    @property
    def region_prefiltered(self) -> bool:
        return bool(self.ids.get("countries"))

    def fetch_raw(self) -> Any:
        countries = self.ids.get("countries")
        filters = [{"filterCategoryType": "LOCATION", "filters": [{"filter": c, "subFilters": []} for c in countries]}] \
            if countries else []
        roles, page = [], 0
        while not self._cap(page):
            query = {"page": {"pageSize": self.page_size, "pageNumber": page}, "filters": filters, "searchTerm": "",
                     "experiences": ["CAMPUS", "EARLY_CAREER", "PROFESSIONAL"]}
            try:
                data = self._json("POST", self.URL, json={"query": self.QUERY,
                                                          "variables": {"searchQueryInput": query}})["data"]["roleSearch"]
            except Exception as exc:
                self._partial(exc, len(roles))
                break
            batch = data.get("items") or []
            roles.extend(batch)
            if len(batch) < self.page_size or len(roles) >= (data.get("totalCount") or 0):
                break
            page += 1
        return roles

    def parse(self, raw: Any) -> list[JobPosting]:
        out = {}
        for r in raw:
            rid = str(r["externalSource"]["sourceId"])
            out[rid] = self._posting(
                external_id=rid,
                title=re.sub(r"\s+", " ", r.get("jobTitle") or "").strip(),
                locations=[", ".join(filter(None, [loc.get("city"), loc.get("country")])) for loc in r.get("locations") or []],
                url=f"https://higher.gs.com/roles/{rid}",
                department=r.get("division") or None,
            )
        return list(out.values())


class BofaCareers(AtsAdapter):
    """ids: none (servlets optional, default careers + campus).

    Bank of America's own careers site (registry said "avature": bac.avature.net only appears in its
    link whitelist; applications go to Workday ghr.wd1, campus to Oleeo tal.net). robots.txt Allow: /.
    Verified 2026-12-04: GET https://careers.bankofamerica.com/services/{servlet}?search=getAllJobs
    &start=N&rows=M, where rows is the END index, not a page size (start=10&rows=10 is empty);
    -> {totalMatches, jobsList[{jobRequisitionId, postingTitle, city, country, additionalLocationsList
    "addr, City, state, Country; ...", lob, postedDate MM/DD/YYYY, jcrURL, jobDescriptionExternal
    (campus only)}]}. jobssearchservlet 2059 jobs in one request (~2 s), campusjobssearchservlet 26.
    The country= parameter is ignored by the servlet, so Europe scoping is the classifier's.
    """
    ats = "bofa"
    page_size = 3000
    HOST = "https://careers.bankofamerica.com"

    def fetch_raw(self) -> Any:
        jobs = []
        for servlet in self.ids.get("servlets") or ["jobssearchservlet", "campusjobssearchservlet"]:
            start = 0
            while not self._cap(start // self.page_size):
                try:
                    data = self._json("GET", f"{self.HOST}/services/{servlet}",
                                      params={"search": "getAllJobs", "start": start, "rows": start + self.page_size})
                except Exception as exc:
                    self._partial(exc, len(jobs))
                    break
                batch = data.get("jobsList") or []
                jobs.extend(batch)
                start += self.page_size
                if len(batch) < self.page_size or start >= (data.get("totalMatches") or 0):
                    break
        return jobs

    def parse(self, raw: Any) -> list[JobPosting]:
        out = {}
        for j in raw:
            extra = [p.split(",") for p in (j.get("additionalLocationsList") or "").split(";") if p.strip()]
            date = j.get("postedDate") or ""
            text = _text(j.get("jobDescriptionExternal"))
            out[str(j["jobRequisitionId"])] = self._posting(
                external_id=str(j["jobRequisitionId"]),
                title=(j.get("postingTitle") or "").strip(),
                locations=[", ".join(filter(None, [j.get("city"), j.get("country")]))]
                + [", ".join(filter(None, [p[-3].strip(), p[-1].strip()])) for p in extra if len(p) >= 3],
                url=f"{self.HOST}{j['jcrURL']}" if j.get("jcrURL") else j.get("externalUrl"),
                department=j.get("lob") or None,
                posted_at=datetime.strptime(date, "%m/%d/%Y").replace(tzinfo=timezone.utc)
                if re.fullmatch(r"\d\d/\d\d/\d{4}", date) else None,
                description=text[:2000] or None,
            )
        return list(out.values())


def _strip_postcode(location: str) -> str:
    """"Rotterdam, NL, 3194" / "Paris, 75, FR" -> "Rotterdam, NL" / "Paris, FR" (geo.locate trips on the digits)."""
    return ", ".join(p.strip() for p in location.split(",") if p.strip() and not re.search(r"\d", p))


class SuccessFactors(AtsAdapter):
    """ids: host (the SAP SuccessFactors Recruiting Marketing "RMK" career site, e.g. "jobs.example.com"),
    country (optional ISO-2, appended to the slug city when tiles show no location, e.g. "DE").

    career*.successfactors.eu itself is robots "Disallow: /", and RMK sites disallow /services/ (the RSS
    feed), but allow the server-rendered search: GET https://{host}/search/?q=&startrow=N (25 per page,
    "Showing 1 to 25 of 481" / "Results <b>1 - 25</b> of <b>183</b>"). Two layouts, both parsed:
    tiles (<li class="job-tile job-id-N"> with desktop-section-{location|multilocation|dept|date}-value
    divs; several locations joined by " • ") and the classic table (<tr class="data-row"> with jobLocation,
    jobDepartment, jobDate spans). Locations look like "Ulm, DE, 89077" (postcode stripped).
    Verified 2026-12-04: jobs.hensoldt.net 481 (tiles), jobs.cfm.com 21 (tiles), careers.qinetiq.com 183 (table).
    2026-12-05: jobs.knds.de 284 (German "Es werden 1 bis 25 von 284", tiles with title only).
    """
    ats = "successfactors"
    page_size = 25
    ROW = re.compile(r'<li class="job-tile |<tr class="data-row')
    # on the tag-stripped page; the old untagged \D* version matched "Results.init({ ... 2" in a script (KNDS)
    TOTAL = re.compile(r"(?:Showing|Results|Es werden)\s+\d+\s*(?:to|bis|-|–)\s*\d+\s+(?:of|von)\s+([\d,.]+)")

    def fetch_raw(self) -> Any:
        pages, start, total = [], 0, None
        while not self._cap(len(pages)):
            try:
                resp = session().get(f"https://{self.ids['host']}/search/", params={"q": "", "startrow": start})
                resp.raise_for_status()
            except Exception as exc:
                self._partial(exc, len(pages))
                break
            pages.append(resp.text)
            rows = len(self.ROW.findall(resp.text))
            m = self.TOTAL.search(re.sub(r"<[^>]+>", " ", resp.text))
            total = int(re.sub(r"\D", "", m.group(1))) if m else total
            start += rows
            if not rows or (total is not None and start >= total):
                break
        return pages

    def parse(self, raw: Any) -> list[JobPosting]:
        out = {}
        for page in raw:
            for row in self.ROW.split(page)[1:]:
                link = re.search(r'class="jobTitle-link[^"]*"[^>]*href="(/job/[^"]+/(\d+)/)"[^>]*>(.*?)</a>'
                                 r'|href="(/job/[^"]+/(\d+)/)"[^>]*class="jobTitle-link[^"]*"[^>]*>(.*?)</a>', row, re.S)
                if not link:
                    continue
                href, job_id, title = link.group(1, 2, 3) if link.group(1) else link.group(4, 5, 6)
                fields = {k: _text(v) for k, v in re.findall(r'desktop-section-(\w+)-value">(.*?)</div>', row, re.S)}
                for k, v in re.findall(r'class="job(Location|Department|Date)">(.*?)</span>', row, re.S):
                    fields.setdefault(k.lower(), _text(v))
                # tiles without a location section (jobs.knds.de): the city is the slug's first segment
                locs = fields.get("multilocation") or fields.get("location") or ", ".join(filter(None, [
                    urllib.parse.unquote(href.split("/")[2].split("-")[0]), self.ids.get("country")]))
                date = fields.get("date") or ""
                try:
                    posted = datetime.strptime(date, "%b %d, %Y").replace(tzinfo=timezone.utc)
                except ValueError:
                    posted = None
                out[job_id] = self._posting(
                    external_id=job_id, title=_text(title),
                    locations=[_strip_postcode(loc) for loc in locs.split("•")],
                    url=f"https://{self.ids['host']}{html.unescape(href)}",
                    department=fields.get("dept") or fields.get("department") or None,
                    posted_at=posted)
        return list(out.values())


class JobShop(AtsAdapter):
    """ids: host (a talents-connect / job-shop.com career site, e.g. "careers.example.com").

    Deutsche Börse's careers site (registry said "successfactors": that is only the apply backend,
    career5.successfactors.eu, robots "Disallow: /"). robots.txt disallows /api/ and /_/, so:
    GET https://{host}/search lists every open job in a <noscript> block (title + /jobs/<slug>/<uuid>),
    without locations; each job page carries a schema.org JobPosting (jobLocation.name "Luxembourg, LU",
    datePosted, description, occupationalCategory). Verified 2026-12-04: careers.deutsche-boerse.com 145
    on /search (its sitemap-jobs.xml lists 149; the extras are not on the public search).
    ponytail: job pages are fetched only for titles not classified "experienced" (those are dropped by
    the notify policy anyway; ~100 of 145 pages, 1 s apart). Experienced ones are returned without location.
    """
    ats = "jobshop"
    page_cap = 300  # job pages per run
    LINK = re.compile(r'<li><a href="(https://[^"]+/jobs/[^"]+/([0-9a-f-]{36}))">(.*?)</a></li>')

    def fetch_raw(self) -> Any:
        resp = session().get(f"https://{self.ids['host']}/search")
        resp.raise_for_status()
        jobs = {job_id: {"url": url, "title": _text(title)} for url, job_id, title in self.LINK.findall(resp.text)}
        fetched = 0
        for job in jobs.values():
            if seniority(job["title"]) == "experienced" or self._cap(fetched):
                continue
            try:
                page = session().get(job["url"])
                page.raise_for_status()
            except Exception as exc:
                self.incomplete = True
                logger.warning("jobshop/%s: job page %s failed, kept without location: %s", self.company, job["url"], exc)
                continue
            fetched += 1
            job["ld"] = self._job_posting(page.text)
        return jobs

    @staticmethod
    def _job_posting(page: str) -> dict | None:
        for block in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', page, re.S):
            try:
                data = json.loads(block)
            except ValueError:
                continue
            for g in data.get("@graph", [data]) if isinstance(data, dict) else data:
                if isinstance(g, dict) and g.get("@type") == "JobPosting":
                    return g
        return None

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for job_id, job in raw.items():
            ld = job.get("ld") or {}
            places = ld.get("jobLocation") or []
            places = places if isinstance(places, list) else [places]
            text = _text(ld.get("description"))
            posted = _iso(ld.get("datePosted"))  # date only ("2026-12-04") parses naive
            out.append(self._posting(
                external_id=job_id, title=job["title"], url=job["url"],
                locations=[p.get("name") or ", ".join(filter(None, [(p.get("address") or {}).get("addressLocality"),
                                                                     (p.get("address") or {}).get("addressCountry")]))
                           for p in places],
                department=ld.get("occupationalCategory") or None,
                posted_at=posted and posted.replace(tzinfo=posted.tzinfo or timezone.utc),
                description=text[:2000] or None))
        return out


class Beesite(AtsAdapter):
    """ids: tenant (api-{tenant}.beesite.de), job_url (template with {id} for relative PositionURIs),
    endpoints (default ["search", "graduatesearch"]), api (optional base URL for a self-hosted API).
    2026-12-11: Commerzbank runs the same API at https://api-jobs.commerzbank.com (no robots.txt; "search" only,
    392 jobs, absolute PositionURIs).

    Deutsche Bank (careers.db.com) runs a Vue job module on the beesite (milch & zucker) API; no robots.txt
    on the API host (404 = allowed). Verified 2026-12-04:
    GET https://api-{tenant}.beesite.de/{search|graduatesearch}/?data=<json {LanguageCode, SearchParameters
    {FirstItem (1-based), CountItem, MatchedObjectDescriptor [fields]}, SearchCriteria []}>
    -> {SearchResult {SearchResultCountAll, SearchResultItems[{MatchedObjectDescriptor {PositionID, PositionTitle,
    PositionURI, PositionLocation[{CityName, Country (numeric code), CountryName (German!)}], JobCategory[{Name}],
    PublicationStartDate}}]}}. search = 1849 professional roles (PositionURI "/index.php?ac=jobad&id=N", shown at
    #/professional/job/N); graduatesearch = 67 programmes (absolute db.recsolu.com URLs). Country codes are mapped
    to English via GET /lookup/country/lang/2 (one request). Descriptions come back null, so title-only classification.
    ponytail: the German "azubi" module (Ausbildung) isn't fetched; add its endpoint to `endpoints` if wanted.
    """
    ats = "beesite"
    page_size = 500
    FIELDS = ["PositionID", "PositionTitle", "PositionURI", "PositionLocation.Country", "PositionLocation.CountryName",
              "PositionLocation.CityName", "JobCategory.Name", "PublicationStartDate"]

    def fetch_raw(self) -> Any:
        api = self.ids.get("api") or f"https://api-{self.ids['tenant']}.beesite.de"
        lookup = self._json("GET", f"{api}/lookup/country/lang/2")
        countries = {str(c["id"]): c["label"] for c in lookup["lookup"]["items"]}
        items = []
        for endpoint in self.ids.get("endpoints") or ["search", "graduatesearch"]:
            first, pages = 1, 0
            while not self._cap(pages):
                query = {"LanguageCode": "en", "SearchCriteria": [], "SearchParameters": {
                    "FirstItem": first, "CountItem": self.page_size, "MatchedObjectDescriptor": self.FIELDS,
                    "Sort": [{"Criterion": "PublicationStartDate", "Direction": "DESC"}]}}
                try:
                    data = self._json("GET", f"{api}/{endpoint}/", params={"data": json.dumps(query)})["SearchResult"]
                except Exception as exc:
                    self._partial(exc, len(items))
                    break
                batch = data.get("SearchResultItems") or []
                items.extend(i["MatchedObjectDescriptor"] for i in batch)
                first, pages = first + len(batch), pages + 1
                if not batch or first > (data.get("SearchResultCountAll") or 0):
                    break
        return {"countries": countries, "items": items}

    def parse(self, raw: Any) -> list[JobPosting]:
        out = {}
        for j in raw["items"]:
            uri = j.get("PositionURI") or ""
            posted = _iso(j.get("PublicationStartDate"))  # date only, parses naive
            out[str(j["PositionID"])] = self._posting(
                external_id=str(j["PositionID"]),
                title=html.unescape(j.get("PositionTitle") or "").strip(),
                locations=[", ".join(filter(None, [p.get("CityName"),
                                                   raw["countries"].get(str(p.get("Country"))) or p.get("CountryName")]))
                           for p in j.get("PositionLocation") or []],
                url=uri if uri.startswith("http") else self.ids["job_url"].format(id=j["PositionID"]),
                department=next((c["Name"] for c in j.get("JobCategory") or [] if c.get("Name")), None),
                posted_at=posted and posted.replace(tzinfo=timezone.utc),
            )
        return list(out.values())


class SgCareers(AtsAdapter):
    """ids: host (Société Générale's Drupal careers site, "careers.societegenerale.com").

    The registry said "taleo": socgen.taleo.net/careersection/... only redirects to the careers site, and
    the apply links go to Oracle Recruiting (site CX_1, but only ~200 of the ~1000 jobs are there). The site's
    own search is the complete list. robots.txt disallows /search/ and /search? only. Verified 2026-12-04:
    GET /en/search (session cookie + drupalSettings {csrfToken, quantum.base_url}),
    GET /sg-careers-offers/get-token (X-CSRF-Token) -> {token},
    POST /search-proxy.php (X-Proxy-URL: {base_url}/search-profile, Authorization-API: Bearer token) with the
    page's own query (profile ces_profile_sgcareers, sourcestr6 = job, skipCount/skipFrom) ->
    Result.Docs[{sourcestr4 (offer id), title, url1, sourcestr7 "City, Country", sourcestr8 contract type,
    sourcestr10 family, sourcevarchar2 html description, sourcedatetime1}], TotalCount 1056 (940 unique offers:
    some exist in both en and fr; en wins). The contract type ("Internship", "Trainee") goes into the
    description as "Contract: X", which classify reads when the (often French) title says nothing.
    """
    ats = "sgcareers"
    page_size = 1000

    def fetch_raw(self) -> Any:
        site = f"https://{self.ids['host']}"
        page = session().get(f"{site}/en/search")
        page.raise_for_status()
        settings = json.loads(re.search(r'data-drupal-selector="drupal-settings-json">(.*?)</script>',
                                        page.text, re.S).group(1))
        token = self._json("GET", f"{site}/sg-careers-offers/get-token", headers={
            "X-Requested-With": "XMLHttpRequest", "X-CSRF-Token": settings["csrfToken"]})["token"]
        headers = {"X-Proxy-URL": settings["quantum"]["base_url"] + "/search-profile",
                   "Authorization-API": f"Bearer {token}"}
        docs, pages = [], 0
        while not self._cap(pages):
            body = {"profile": "ces_profile_sgcareers", "lang": "en", "responseType": "SearchResult", "query": {
                "advanced": [{"type": "simple", "name": "sourcestr6", "op": "eq", "value": "job"}],
                "skipCount": self.page_size, "skipFrom": len(docs), "sort": "sourcedatetime1.desc"}}
            try:
                data = self._json("POST", f"{site}/search-proxy.php", json=body, headers=headers)
            except Exception as exc:
                self._partial(exc, len(docs))
                break
            batch = (data.get("Result") or {}).get("Docs") or []
            docs.extend(batch)
            pages += 1
            if not batch or len(docs) >= int(data.get("TotalCount") or 0):
                break
        return docs

    def parse(self, raw: Any) -> list[JobPosting]:
        out = {}
        for d in sorted(raw, key=lambda d: not (d.get("url1") or "").endswith("-en")):  # en first, then fr
            job_id = d.get("sourcestr4")
            if not job_id or job_id in out:
                continue
            posted = _iso(d.get("sourcedatetime1"))
            contract = d.get("sourcestr8")
            text = _text(d.get("sourcevarchar2"))
            out[job_id] = self._posting(
                external_id=job_id, title=html.unescape(d.get("title") or "").strip(), url=d.get("url1"),
                locations=[d.get("sourcestr7")], department=d.get("sourcestr10") or None,
                posted_at=posted and posted.replace(tzinfo=timezone.utc),
                description=(f"Contract: {contract}\n" if contract else "") + text[:2000] or None)
        return list(out.values())


class SaabCareers(AtsAdapter):
    """ids: none (saab.com/career/job-opportunities).

    Saab's Episerver careers page renders every open job server-side in one page (no API, no paging;
    robots.txt "Allow: /", site terms have no automated-access clause). Each row: type (job family),
    location (city only, or "Multiple Locations"), /career/job-opportunities/<slug>, title, end date.
    The <select name="country"> lists "Sweden (436)" etc.; ?country=<name> filters server-side, so it
    fetches the page once for the options, then once per European country to know each job's country
    (verified 2026-12-05: 620 jobs, 14 countries, 7 in Europe -> 8 requests, ~500 postings).
    """
    ats = "saab"
    URL = "https://www.saab.com/career/job-opportunities"
    OPTION = re.compile(r'<option value="([^"]+)"\s*>[^<]*\((\d+)\)')
    ROW = re.compile(r'<div class="item">\s*<div class="left-side">\s*<div class="type">(.*?)</div>\s*'
                     r'<div class="location">(.*?)</div>.*?<a href="(/career/job-opportunities/[^"]+)">([^<]*)<', re.S)

    def _page(self, **params) -> str:
        resp = session().get(self.URL, params=params or None)
        resp.raise_for_status()
        return resp.text

    def fetch_raw(self) -> Any:
        select = self._page().split('<select name="country"', 1)[-1].split("</select>", 1)[0]
        rows = []
        for value, count in self.OPTION.findall(select):
            country = html.unescape(value)
            if not europe_country(country):
                continue
            try:
                found = [(*r, country) for r in self.ROW.findall(self._page(country=country))]
            except Exception as exc:
                self._partial(exc, len(rows))
                continue
            if len(found) < int(count):
                self.incomplete = True
                logger.warning("saab/%s: %s lists %s jobs, parsed %d", self.company, country, count, len(found))
            rows.extend(found)
        return rows

    def parse(self, raw: Any) -> list[JobPosting]:
        return [self._posting(
            external_id=path.rsplit("/", 1)[-1], title=_text(title),
            locations=[f"{_text(city)}, {country}"], url=f"https://www.saab.com{path}",
            department=_text(family) or None,
        ) for family, city, path, title, country in raw]


class BaeJobsearch(AtsAdapter):
    """ids: levels (optional, default LEVELS: the early-career "level of experience" facet values).

    BAE Systems' www/careers sites sit behind Incapsula (HTTP 403 + challenge script: not touched).
    jobsearch.baesystems.com (UK + international listings, WordPress + FacetWP; robots only blocks
    /wp-admin/; the www site terms have a generic copyright clause, no robots/scraping wording) is open.
    Its /wp-json/wp/v2 job endpoint needs a login, but the search page renders the filtered results
    server-side from FacetWP URL params. Verified 2026-12-05:
    GET /search-and-apply?_level_of_experience_checkboxes=<csv, OR within the facet>&_paged=N -> 9 job cards
    (a.job-card__link href /job/<slug>, .job-card__location "Glasgow, UK", h3 title, snippet) and
    FWP_JSON.preload_data.settings.pager {total_rows, total_pages}. 395 jobs, 33 early-career (4 pages).
    The country facet ANDs its values (UK+Poland -> 0), so Europe scoping stays with the classifier.
    """
    ats = "bae"
    URL = "https://jobsearch.baesystems.com/search-and-apply"
    LEVELS = ("graduates", "undergraduates", "undergraduate-placements", "industrial-placements", "summer-internships",
              "work-experience", "trainee", "insight-experiences", "graduate-insight-experiences",
              "apprentice-insight-experiences", "degree-apprenticeship", "higher-apprenticeship",
              "advanced-apprenticeship", "intermediate-apprenticeship", "t-level-placements")
    CARD = re.compile(r'<a class="job-card__link" href="(https://jobsearch\.baesystems\.com/job/([^"/]+))/?">.*?'
                      r'job-card__location">(.*?)</div>\s*<h3>(.*?)</h3>.*?job-card__text">(.*?)</div>', re.S)

    def fetch_raw(self) -> Any:
        levels = ",".join(self.ids.get("levels") or self.LEVELS)
        jobs: dict[str, tuple] = {}
        page, total, pages = 1, None, 1
        while page <= pages and not self._cap(page - 1):
            try:
                resp = session().get(self.URL, params={"_level_of_experience_checkboxes": levels, "_paged": page})
                resp.raise_for_status()
                pager = json.loads(re.search(r"FWP_JSON = (\{.*?\});", resp.text, re.S).group(1))
                pager = pager["preload_data"]["settings"]["pager"]
            except Exception as exc:
                self._partial(exc, len(jobs))
                return list(jobs.values())
            total, pages = int(pager.get("total_rows") or 0), int(pager.get("total_pages") or 0)
            for card in self.CARD.findall(resp.text):
                jobs.setdefault(card[1], card)
            page += 1
        if total is not None and len(jobs) < total:
            self.incomplete = True  # FacetWP sorts by date; ties may shuffle between pages
            logger.warning("bae/%s: %d of %d jobs after paging, listing incomplete", self.company, len(jobs), total)
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        return [self._posting(external_id=slug, title=_text(title), locations=[_text(loc)], url=url,
                              description=_text(snippet) or None)
                for url, slug, loc, title, snippet in raw]


class RollsRoyceJobs(AtsAdapter):
    """ids: none (careers.rolls-royce.com/en/jobs).

    The careers site's Vue job list reads a Connect iD API (robots.txt on the API host: 404, the site's own
    robots only blocks CMS paths). Verified 2026-12-11:
    GET https://rollsroyceats-prod-api.connectid.cloud/auth/gettoken -> {token} (anonymous JWT, 1 h), then
    POST /api/jobs?page=N&perPage=500 with {} and "Authorization: Bearer <token>" -> {jobs[{id, jobRequisitionId,
    jobTitle, jobDescription (HTML), departmentDesc, postingDate, primaryCity, primaryCountry,
    otherPostingLocations, seniorityDesc ("External - Early Careers", ...), jobTypeDesc, applyUrl (Workday)}],
    meta{totalCount, totalPages}}: 692 jobs in 2 requests (rate limit header: 1000 per 15 min).
    The seniority and job type go into the description ("Seniority: X; Type: Y") for the classifier.
    """
    ats = "rollsroyce"
    API = "https://rollsroyceats-prod-api.connectid.cloud"
    page_size = 500

    def fetch_raw(self) -> Any:
        headers = {"Origin": "https://careers.rolls-royce.com", "Referer": "https://careers.rolls-royce.com/"}
        token = self._json("GET", f"{self.API}/auth/gettoken", headers=headers)["token"]
        headers["Authorization"] = f"Bearer {token}"
        jobs, page = [], 1
        while not self._cap(page - 1):
            try:
                data = self._json("POST", f"{self.API}/api/jobs", params={"page": page, "perPage": self.page_size},
                                  json={}, headers=headers)
            except Exception as exc:
                self._partial(exc, len(jobs))
                break
            jobs.extend(data.get("jobs") or [])
            if page >= int((data.get("meta") or {}).get("totalPages") or 0):
                break
            page += 1
        return jobs

    def parse(self, raw: Any) -> list[JobPosting]:
        out = {}
        for j in raw:
            others = j.get("otherPostingLocations") or []
            others = others if isinstance(others, list) else [others]
            facts = "; ".join(f"{k}: {j[f]}" for k, f in (("Seniority", "seniorityDesc"), ("Type", "jobTypeDesc")) if j.get(f))
            text = _text(j.get("jobDescription"))
            out[str(j["jobRequisitionId"])] = self._posting(
                external_id=str(j["jobRequisitionId"]), title=(j.get("jobTitle") or "").strip(),
                locations=[", ".join(filter(None, [j.get("primaryCity"), j.get("primaryCountry")]))]
                + [o if isinstance(o, str) else ", ".join(filter(None, [o.get("city"), o.get("country")])) for o in others],
                url=j.get("applyUrl"), department=j.get("departmentDesc") or None,
                posted_at=_iso(j.get("postingDate")),
                description=(f"{facts}\n" if facts else "") + text[:2000] or None)
        return list(out.values())


class HtmlList(AtsAdapter):
    """ids: url, pattern, params (optional dict), page_param (optional), country (optional),
    region_prefiltered (optional bool: every job on the board is in Europe, e.g. Zalando).

    A careers page that renders every job server-side as a list, matched by `pattern` from the registry: a regex
    (re.S) with named groups `url` (absolute or relative to `url`) and `title`, and optionally `id` (default: the
    url), `location`, `department`. With `page_param`, pages 1, 2, ... are fetched until one adds no new job
    (page_cap applies). `country` is appended to a location geo can't place (city-only cards on a board the
    request already scoped to that country, e.g. Diehl's co[]=DE).
    Verified 2026-12-11: aiven.io/careers/job (45, one page), new.diehl.com/career/en/vacancy/search-result
    (htmx fragment, d=3 = Diehl Defence, p=1..28, 12 per page), jobs.zalando.com/en/jobs (?page=, 15 per page),
    ducklabs.com/careers (3).
    ponytail: one regex per site; a redesign breaks it loudly (0 jobs -> scraper failure, health alert).
    """
    ats = "html"

    @property
    def region_prefiltered(self) -> bool:
        return bool(self.ids.get("region_prefiltered"))

    def fetch_raw(self) -> Any:
        rx = re.compile(self.ids["pattern"], re.S)
        rows: dict[str, dict] = {}
        page = 1
        while not self._cap(page - 1):
            params = dict(self.ids.get("params") or {})
            if self.ids.get("page_param"):
                params[self.ids["page_param"]] = page
            try:
                resp = session().get(self.ids["url"], params=params or None)
                if page > 1 and resp.status_code == 404:  # past the last page (Diehl)
                    break
                resp.raise_for_status()
            except Exception as exc:
                self._partial(exc, len(rows))
                break
            before = len(rows)
            for m in rx.finditer(resp.text):
                row = {k: v for k, v in m.groupdict().items() if v is not None}
                row["url"] = urllib.parse.urljoin(resp.url, html.unescape(row["url"]))
                rows.setdefault(row.get("id") or row["url"], row)
            if not self.ids.get("page_param") or len(rows) == before:
                break
            page += 1
        if not rows:
            raise ValueError(f"html/{self.company}: pattern matched nothing on {self.ids['url']}")
        return list(rows.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        country = self.ids.get("country")
        out = []
        for r in raw:
            loc = _text(r.get("location"))
            if loc and country and not locate(loc)[0]:
                loc = f"{loc}, {country}"
            out.append(self._posting(external_id=r.get("id") or r["url"], title=_text(r["title"]), url=r["url"],
                                     locations=[loc], department=_text(r.get("department")) or None))
        return out


class SitemapJobs(JobShop):
    """ids: sitemap (URL), match (regex for job URLs in it; group 1 = the job id).

    Career sites whose sitemap lists every open job and whose job pages carry a schema.org JobPosting
    (parsed as in JobShop). One request per job page, 1 s apart (host gate). Verified 2026-12-11:
    werkenbijabnamro.nl/sitemap.vacancy.xml (114 /vacature/<id>/ pages; robots allows them),
    jobs.deel.com/klarna/sitemap.xml (91 /klarna/job-details/<uuid>/overview pages; robots asks for
    per-org sitemaps, disallows /api/ and the application pages only).
    """
    ats = "sitemap"

    def fetch_raw(self) -> Any:
        resp = session().get(self.ids["sitemap"])
        resp.raise_for_status()
        rx = re.compile(self.ids["match"])
        jobs = {}
        for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", resp.text):
            m = rx.search(html.unescape(loc))
            if m:
                jobs.setdefault(m.group(1), {"url": html.unescape(loc), "title": ""})
        fetched = 0
        for job in jobs.values():
            if self._cap(fetched):
                self.incomplete = True
                break
            try:
                page = session().get(job["url"])
                page.raise_for_status()
            except Exception as exc:
                self._partial(exc, fetched)
                continue
            fetched += 1
            job["ld"] = self._job_posting(page.text)
            job["title"] = html.unescape((job["ld"] or {}).get("title") or "").strip()
        return {k: v for k, v in jobs.items() if v.get("ld")}


class Gem(AtsAdapter):
    """ids: board (jobs.gem.com/<board>).

    Verified 2026-12-11: GET https://api.gem.com/job_board/v0/{board}/job_posts/ -> a bare list, unpaginated,
    Greenhouse-like rows {id, title, absolute_url, location{name}, departments[{name}], content (HTML),
    first_published_at} (questdb-com: 3).
    """
    ats = "gem"

    def fetch_raw(self) -> Any:
        return self._json("GET", f"https://api.gem.com/job_board/v0/{self.ids['board']}/job_posts/")

    def parse(self, raw: Any) -> list[JobPosting]:
        return [self._posting(
            external_id=str(j.get("id") or j["absolute_url"]), title=(j.get("title") or "").strip(),
            locations=re.split(r";|\s\|\s", (j.get("location") or {}).get("name") or ""),
            url=j.get("absolute_url"),
            department=next((d.get("name") for d in j.get("departments") or [] if d.get("name")), None),
            posted_at=_iso(j.get("first_published_at") or j.get("first_published")),
            description=_text(j.get("content"))[:2000] or None,
        ) for j in raw]


class DeShawCareers(AtsAdapter):
    """ids: none (www.deshaw.com/careers).

    D. E. Shaw's own Next.js careers page embeds every posting in __NEXT_DATA__ (props.pageProps.regularJobs and
    .internships: {id, displayName, office[{name}], header[], category[], data (jobUrl; a JSON string or an
    object)}); robots.txt allows /careers. Verified 2026-12-11: 92 regular + 5 internships in one request; job
    pages at /careers/job/<jobUrl>. Offices are city names (London) or "Worldwide"/"Off-site".
    """
    ats = "deshaw"
    URL = "https://www.deshaw.com/careers"

    def fetch_raw(self) -> Any:
        resp = session().get(self.URL)
        resp.raise_for_status()
        props = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', resp.text, re.S).group(1))
        props = props["props"]["pageProps"]
        return (props.get("regularJobs") or []) + (props.get("internships") or [])

    def parse(self, raw: Any) -> list[JobPosting]:
        out = {}
        for j in raw:
            data = j.get("data") or {}
            data = json.loads(data) if isinstance(data, str) else data
            path = data.get("jobUrl")
            out[str(j["id"])] = self._posting(
                external_id=str(j["id"]), title=(j.get("displayName") or "").strip(),
                locations=[o.get("name") for o in j.get("office") or []],
                url=f"{self.URL}/job/{path}" if path else self.URL,
                department=", ".join(j.get("category") or []) or None)
        return list(out.values())


class Phenom(AtsAdapter):
    """ids: host, lang ("en_global"), site_country ("global"), job_path ("/global/en/job/"), countries (optional:
    the site's country facet values to keep, server-side).

    Phenom People career sites. robots.txt blocks tracking/apply/chatbot paths, not the search widget. Verified
    2026-12-11 on careers.allianz.com: POST https://{host}/widgets {"ddoKey": "refineSearch", "lang", "country",
    "siteType": "external", "from", "size" (100 accepted), "selected_fields": {"country": [...]}, ...} ->
    refineSearch{totalHits, data{jobs[{jobId, title, multi_location_array[{cityCountry}], category, type,
    employmentType, jobLevel, postedDate}], aggregations}}. Allianz: 1746 jobs, 1112 in its 21 European
    countries = 12 requests. Job pages at {job_path}{jobId}. jobLevel/type go into the description for classify.
    ponytail: countries fixed in the registry; a country with no jobs on the day it was set up is missed.
    """
    ats = "phenom"
    page_size = 100
    incremental = True  # sortBy "Most recent"

    @property
    def region_prefiltered(self) -> bool:
        return bool(self.ids.get("countries"))

    def fetch_raw(self) -> Any:
        url = f"https://{self.ids['host']}/widgets"
        headers = {"Origin": f"https://{self.ids['host']}", "Referer": f"https://{self.ids['host']}/"}
        jobs: dict[str, dict] = {}
        page = 0
        while not self._cap(page):
            body = {"ddoKey": "refineSearch", "lang": self.ids.get("lang", "en_global"), "deviceType": "desktop",
                    "country": self.ids.get("site_country", "global"), "pageName": "search-results",
                    "siteType": "external", "sortBy": "Most recent", "subsearch": "", "keywords": "", "global": True,
                    "from": page * self.page_size, "size": self.page_size, "jobs": True, "counts": False,
                    "all_fields": [], "clearAll": False, "jdsource": "facets", "isSliderEnable": False,
                    "locationData": {},
                    "selected_fields": {"country": self.ids["countries"]} if self.ids.get("countries") else {}}
            try:
                data = self._json("POST", url, json=body, headers=headers)["refineSearch"]
            except Exception as exc:
                self._partial(exc, len(jobs))
                break
            batch = (data.get("data") or {}).get("jobs") or []
            for j in batch:
                jobs.setdefault(str(j["jobId"]), j)
            page += 1
            if len(batch) < self.page_size or self._seen_before(batch) or page * self.page_size >= (data.get("totalHits") or 0):
                break
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        base = f"https://{self.ids['host']}{self.ids.get('job_path', '/global/en/job/')}"
        out = []
        for j in raw:
            facts = "; ".join(f"{k}: {j[f]}" for k, f in (("Level", "jobLevel"), ("Type", "type"),
                                                         ("Contract", "employmentType")) if j.get(f))
            text = _text(j.get("descriptionTeaser"))
            out.append(self._posting(
                external_id=str(j["jobId"]), title=(j.get("title") or "").strip(),
                locations=[loc.get("cityCountry") or loc.get("location") for loc in j.get("multi_location_array") or []]
                or [", ".join(filter(None, [j.get("city"), j.get("country")]))],
                url=f"{base}{j['jobId']}", department=j.get("category") or None,
                posted_at=_iso((j.get("postedDate") or "").replace("+0000", "+00:00")),
                description=(f"{facts}\n" if facts else "") + text[:2000] or None))
        return out


class Cornerstone(AtsAdapter):
    """ids: corp (the "c=" value, e.g. "career-ohb"), site_id (careersite number in the URL).

    Cornerstone OnDemand career sites. robots.txt: "Crawl-delay: 10" (registry host_limits keep 10 s on csod.com).
    Verified 2026-12-11 (OHB, careersite 4; careersite 1 is an empty legacy site):
    GET https://{corp}.csod.com/ux/ats/careersite/{site}/home?c={corp} embeds csod.context {token (anonymous JWT),
    endpoints.cloud, cultureID, cultureName}; POST {cloud}rec-job-search/external/jobs (Bearer token)
    {careerSiteId, careerSitePageId, pageNumber, pageSize (100 accepted), cultureId, ...} ->
    data{totalCount, requisitions[{requisitionId, displayJobTitle, locations[{city, country (ISO-2)}],
    postingEffectiveDate "dd/mm/yyyy" or "dd.mm.yyyy", externalDescription}]}: 267 jobs = 3 requests.
    """
    ats = "cornerstone"
    page_size = 100

    def fetch_raw(self) -> Any:
        corp, site = self.ids["corp"], self.ids["site_id"]
        page = session().get(f"https://{corp}.csod.com/ux/ats/careersite/{site}/home", params={"c": corp})
        page.raise_for_status()
        ctx = json.loads(re.search(r"csod\.context=(\{.*?\});", page.text, re.S).group(1))
        jobs: dict[int, dict] = {}
        number = 1
        while not self._cap(number - 1):
            body = {"careerSiteId": site, "careerSitePageId": site, "pageNumber": number, "pageSize": self.page_size,
                    "cultureId": ctx.get("cultureID"), "cultureName": ctx.get("cultureName"), "searchText": "",
                    "states": [], "countryCodes": [], "cities": [], "placeID": "", "radius": None,
                    "postingsWithinDays": None, "customFieldCheckboxKeys": [], "customFieldDropdowns": [],
                    "customFieldRadios": []}
            try:
                data = self._json("POST", f"{ctx['endpoints']['cloud']}rec-job-search/external/jobs", json=body,
                                  headers={"Authorization": f"Bearer {ctx['token']}"})["data"]
            except Exception as exc:
                self._partial(exc, len(jobs))
                break
            batch = data.get("requisitions") or []
            for j in batch:
                jobs[j["requisitionId"]] = j
            if len(batch) < self.page_size or len(jobs) >= int(data.get("totalCount") or 0):
                break
            number += 1
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        corp, site = self.ids["corp"], self.ids["site_id"]
        out = []
        for j in raw:
            try:
                posted = datetime.strptime((j.get("postingEffectiveDate") or "").replace("/", "."), "%d.%m.%Y").replace(
                    tzinfo=timezone.utc)  # day first: "11/12/2026" or "11.12.2026" on 11 Dec
            except ValueError:
                posted = None
            out.append(self._posting(
                external_id=str(j["requisitionId"]), title=(j.get("displayJobTitle") or "").strip(),
                locations=[", ".join(filter(None, [loc.get("city"), loc.get("country")])) for loc in j.get("locations") or []],
                url=f"https://{corp}.csod.com/ux/ats/careersite/{site}/home/requisition/{j['requisitionId']}?c={corp}",
                posted_at=posted, description=_text(j.get("externalDescription"))[:2000] or None))
        return out


class BrassRing(AtsAdapter):
    """ids: host ("jobs.ubs.com"), partner_id, links ([[site_id, link_id], ...]: the career site's own
    "searchResults" link queries, e.g. professionals and students/graduates).

    IBM Kenexa BrassRing "TGnewUI" sites (robots.txt on jobs.ubs.com: 404). Verified 2026-12-11 (UBS):
    GET https://{host}/TGnewUI/Search/home/HomeWithPreLoad?partnerid=&siteid=&PageType=searchResults
    &SearchType=linkquery&LinkID= renders the first 50 results into <input id="preLoadJSON"> plus a
    __RequestVerificationToken; then POST /TgNewUI/Search/Ajax/ProcessSortAndShowMoreJobs (same session, header
    RFT = that token) {partnerId, siteId, linkId, pageNumber, SortType "LastUpdated", encryptedSessionValue
    (from preLoadJSON.SmartSearchJSONValue), ...} -> Jobs.Job[{Link, Questions[{QuestionName, Value}]}] with
    reqid, jobtitle, formtext23 (country), department, formtext21 (job area), lastupdated "11-Dec-2026".
    Every page incl. the first is fetched with that sort, so pages don't overlap. UBS: 577 + 46 = 14 requests.
    """
    ats = "brassring"
    page_size = 50

    def fetch_raw(self) -> Any:
        host, partner = self.ids["host"], str(self.ids["partner_id"])
        jobs: dict[str, dict] = {}
        requests = 0
        for site, link in self.ids["links"]:
            listing = (f"https://{host}/TGnewUI/Search/home/HomeWithPreLoad?partnerid={partner}&siteid={site}"
                       f"&PageType=searchResults&SearchType=linkquery&LinkID={link}")
            try:
                page = session().get(listing)
                page.raise_for_status()
                pre = json.loads(html.unescape(re.search(r'id="preLoadJSON" type="hidden" value="([^"]*)"', page.text).group(1)))
                token = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', page.text).group(1)
            except Exception as exc:
                self._partial(exc, len(jobs))
                continue
            search = json.loads(pre["SmartSearchJSONValue"])
            total, seen, number, rows = int(pre.get("TotalCount") or 0), set(), 1, 0
            while rows < total and not self._cap(requests):
                body = {"partnerId": partner, "siteId": str(site), "linkId": str(link), "keyword": "", "location": "",
                        "keywordCustomSolrFields": search.get("KeywordCustomSolrFields"),
                        "locationCustomSolrFields": search.get("LocationCustomSolrFields"), "Latitude": 0,
                        "Longitude": 0, "facetfilterfields": {"Facet": []},
                        "powersearchoptions": {"PowerSearchOption": []}, "SortType": "LastUpdated",
                        "pageNumber": number, "encryptedSessionValue": search.get("EncryptedSessionValue")}
                try:
                    data = self._json("POST", f"https://{host}/TgNewUI/Search/Ajax/ProcessSortAndShowMoreJobs",
                                      json=body, headers={"RFT": token, "X-Requested-With": "XMLHttpRequest",
                                                          "Referer": listing})
                except Exception as exc:
                    self._partial(exc, len(jobs))
                    break
                requests += 1
                batch = (data.get("Jobs") or {}).get("Job") or []
                for j in batch:
                    q = {x.get("QuestionName"): (x.get("Value") or "").strip() for x in j.get("Questions") or []}
                    seen.add(q.get("reqid"))
                    rows += 1
                    jobs.setdefault(q.get("reqid"), {**q, "link": j.get("Link")})
                if not batch:
                    break
                number += 1
            if rows < total:  # rows, not unique reqids: a req posted in two languages comes back twice
                self.incomplete = True
                logger.warning("brassring/%s: site %s listed %d jobs, got %d", self.company, site, total, rows)
        return list(jobs.values())

    def parse(self, raw: Any) -> list[JobPosting]:
        out = []
        for j in raw:
            try:
                posted = datetime.strptime(j.get("lastupdated") or "", "%d-%b-%Y").replace(tzinfo=timezone.utc)
            except ValueError:
                posted = None
            out.append(self._posting(
                external_id=j["reqid"], title=html.unescape(j.get("jobtitle") or "").strip(),
                locations=[j.get("formtext23")], url=j.get("link"),
                department=j.get("formtext21") or j.get("department") or None, posted_at=posted,
                description=_text(j.get("jobdescription"))[:2000] or None))
        return out


ADAPTERS: dict[str, type[AtsAdapter]] = {cls.ats: cls for cls in (
    Greenhouse, Lever, Ashby, SmartRecruiters, Workday, OracleRecruiting, Eightfold, Recruitee, Personio, Workable,
    Teamtailor, IbmCareers, Icims, TalentBrew, GoldmanHigher, BofaCareers, SuccessFactors, JobShop, Beesite, SgCareers,
    AmazonJobs, RheinmetallJobs, SaabCareers, BaeJobsearch, RollsRoyceJobs,
    HtmlList, SitemapJobs, Gem, DeShawCareers, Phenom, Cornerstone, BrassRing,
)}
