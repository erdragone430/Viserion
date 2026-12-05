# Tier-1 recheck (T28, 2026-12-05)

Every tier-1 company that discovery left as `custom_needed` or `failed` was opened by hand
(Chromium render with the Viserion user agent, robots.txt checked, network requests and
"view jobs" / "apply" links followed). Google and Meta are out (owner decision) and were
skipped. Registry entries (`targets/europe_tech.json`, gitignored) were updated; resolved
ones are `verified` + `locked`. Live adapter fetches are from the same day.

| company | outcome | where the listings come from | live fetch |
|---|---|---|---|
| NVIDIA | **resolved** | Eightfold `jobs.nvidia.com`, domain `nvidia.com` ("Find Jobs" links), one location query per European country (Microsoft's list) | 116 postings, 91 European, 45 requests, no page cap |
| Morgan Stanley | **resolved** | Eightfold `morganstanley.eightfold.ai`, domain `morganstanley.com` (career-opportunities-search page); locations UK, Germany, Hungary, France, Ireland (other European countries returned 0) | 80 postings, all European, 12 requests |
| Optiver | **resolved** | Greenhouse `optiverus`: the job pages embed `boards.greenhouse.io/embed/job_board/js?for=optiverus` (global board incl. Amsterdam/London). `optiver` exists but is empty | 147 postings, 1 request |
| Qube Research & Technologies | **resolved** | Greenhouse `quberesearchandtechnologies`: qube-rt.com's app.js calls the boards API directly | 208 postings, 111 European, 1 request |
| G-Research | **resolved** | Workday `gresearch.wd103.myworkdayjobs.com`, site `G-Research` (apply links on gresearch.com/vacancies), facet locationCountry = UK | probe: 61 jobs + UK facet; the adapter fetch afterwards got HTTP 429 twice (Workday per-IP limit), not retried |
| Amazon / AWS | resolved (T29 adapter `amazon`) | `www.amazon.jobs/en/search.json?normalized_country_code[]=<ISO-3>&base_query=<term>`: 28 Europe countries + early-career terms, 708 postings in 18 requests (budget 25) | ats `amazon`, ids.countries |
| Apple | **blocked** (T29) | jobs.apple.com links apple.com/uk/legal/terms/site.html: "You may not use any \"deep-link\", \"page-scrape\", \"robot\", \"spider\" or other automatic device, program, algorithm or methodology ... to access, acquire, copy or monitor any portion of the Site or any Content". The Munich apple scraper is untouched (owner decision, listed for FINAL_REPORT) | — |
| Bloomberg | **blocked** (T30) | Avature `bloomberg.avature.net/careers/SearchJobs` (robots allows `/careers`; RSS feed capped at 20 items). The careers footer links bloomberg.com/notices/tos: "You shall not use or attempt to use any \"scraper,\" \"robot,\" \"bot,\" \"spider,\" \"data mining,\" ... to access, acquire, copy, or monitor any portion of the Service ... without the prior express written consent of BLP" (Service = "this Web site") | — |
| Two Sigma | **blocked** (T30) | Avature `careers.twosigma.com/careers/OpenRoles` (robots allows `/careers`). The careers footer links twosigma.com/legal-disclosures: "You may not use any data mining, robots or similar data gathering and extraction programs or methods, whether automated or manual, to access, acquire, copy or monitor any portion of the Site or any data and content found on the Site, unless such devices or methods are expressly approved in advance by Two Sigma in writing" | — |
| D. E. Shaw | dedicated adapter or watcher | own Next.js site: `www.deshaw.com/careers` embeds every posting in `__NEXT_DATA__` (`regularJobs` 93, `internships`, office per job; London 5). One request gets everything | — |
| Quantum Systems | **resolved** (T32) | `quantum-systems.com/careers` is a Cloudflare 403/404, but `/career-at-quantum-systems/` "OPEN POSITIONS" links `career.quantum-systems.com` = Recruitee (subdomain `quantumsystemsgmbh`, 217 jobs: DE 168, UA 39, RO 14, GB 2). No bot protection on the Recruitee API | ats `recruitee`, ids.subdomain |
| CedarDB | watcher only (T33) | no listings: "Join the Team" is a mailto; watch `https://cedardb.com/about/` | — |
| Citadel | **blocked** | Cloudflare bot challenge: HTTP 403 to plain HTTP, the page loads only after the challenge script runs in a browser; own site, no third-party ATS (`directApply`) and no public API. Getting in means defeating bot protection | — |
| Citadel Securities | **blocked** | same as Citadel | — |
| Google DeepMind | **blocked** | "View open roles" goes to `google.com/about/careers/applications/jobs/results?company=DeepMind`: Google Careers is out (owner decision: robots/ToS) | — |

## Lockheed Martin UK (tier 2, DECISIONS.md)

The Eightfold entry had no location filter and paged the global board (6721 jobs, page cap).
Now `locations` = United Kingdom (85), Germany, Poland, Belgium, Italy (1 each); every other
European country returned 0. Live fetch: 88 postings, 85 European, 13 requests, no page cap.

## Counts

Tier 1 verified with a built adapter: 23/40 (57%) -> 28/40 (70%). Tier 1+2: 68/104 (65%) ->
73/104 (70%). See docs/ats_report.md.
