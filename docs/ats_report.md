# ATS discovery report — 2026-12-11T19:16:50Z

157 companies (+2 covered by another entry).

| status | count |
|---|---|
| verified | 135 |
| blocked | 9 |
| custom_needed | 9 |
| failed | 4 |

| ATS (verified + unverified) | count |
|---|---|
| greenhouse | 45 |
| ashby | 18 |
| workday | 14 |
| eightfold | 6 |
| smartrecruiters | 5 |
| html | 5 |
| successfactors | 4 |
| lever | 4 |
| teamtailor | 3 |
| talentbrew | 3 |
| oracle | 3 |
| icims | 2 |
| sitemap | 2 |
| recruitee | 2 |
| beesite | 2 |
| deshaw | 1 |
| jobshop | 1 |
| rheinmetall | 1 |
| bae | 1 |
| saab | 1 |
| rollsroyce | 1 |
| cornerstone | 1 |
| amazon | 1 |
| ibm | 1 |
| phenom | 1 |
| workable | 1 |
| watch | 1 |
| gem | 1 |
| goldman | 1 |
| bofa | 1 |
| brassring | 1 |
| sgcareers | 1 |

| tier | verified | unverified | custom_needed | failed | other |
|---|---|---|---|---|---|
| 1 | 32 | 0 | 1 | 1 | 6 |
| 2 | 58 | 0 | 4 | 1 | 1 |
| 3 | 45 | 0 | 4 | 2 | 2 |

- Tier 1: 31/40 verified with a built adapter (77%)
- Tier 2: 58/64 verified with a built adapter (90%)
- Tier 3: 45/53 verified with a built adapter (84%)
- **Tier 1+2: 89/104 (85%)**

## Check: verified but tiny board (< 5 jobs) — may be a subsidiary / regional board, not the main one

- tier 2 **DuckDB Labs**: html url=https://ducklabs.com/careers, region_prefiltered=True, pattern=<a[^>]*href="(?P<url>[^"]*/jobs/(?P<id>[a-z0-9_]+)\.html)"[^>]*>(?P<title>[^<]+)</a> — 3 jobs
- tier 2 **JetBrains**: greenhouse board_token=jetbrains — 3 jobs
- tier 2 **LSEG**: workday host=lseg.wd3.myworkdayjobs.com, tenant=lseg, site=Graduate_Careers, search_texts=[''] — 2 jobs
- tier 2 **Mako Trading**: greenhouse board_token=mako — 3 jobs
- tier 2 **Quadrature Capital**: greenhouse board_token=quadraturecapital — 3 jobs
- tier 3 **Polars**: recruitee subdomain=polars — 1 jobs
- tier 3 **QuestDB**: gem board=questdb-com — 3 jobs
- tier 3 **Thales**: smartrecruiters company_identifier=Thales — 2 jobs
- tier 3 **Tinybird**: lever site=tinybird — 1 jobs

## Needs a custom scraper / adapter

| tier | company | category | ATS | Munich scraper | notes |
|---|---|---|---|---|---|
| 1 | Meta | software | custom | yes | no known ATS signature on the careers pages; HTTP 400 https://www.metacareers.com/jobs; recruitee:meta belongs to 'Addis Ababa University', not this company |
| 2 | Marshall Wace | quant_trading | custom |  | T35: mwam.com/join-us has programme pages only, no job listing or ATS link found. no known ATS signature on the careers pages; HTTP 404 https://www.mwam.com/careers/; registry URL failed, used https://www.mwam.com/join-u |
| 2 | Millennium | quant_trading | custom |  | T35 (kept custom_needed so the page watcher stays on): mlp.eightfold.ai: the Eightfold search API answers 403 for this tenant (pcsx and app host); page watcher stays. no known ATS signature on the careers pages; eightfol |
| 2 | Personio | software | custom | yes | no known ATS signature on the careers pages; HTTP 429 https://www.personio.com/about-personio/careers/; recruitee:personio belongs to 'FD Sandbox', not this company; unconfirmed slug guesses (not used): personio:personio |
| 2 | Rohde & Schwarz | defense | custom | yes | no known ATS signature on the careers pages |
| 3 | Balyasny | quant_trading | custom |  | T35: bamfunds.com "Open Roles" = Salesforce Experience site bambusdev.my.site.com (Aura ApexAction calls need framework tokens); left to the page watcher. no known ATS signature on the careers pages T33: programmes/caree |
| 3 | IABG | defense | custom |  | T35: jobboerse.iabg.de is a session/form-driven "engage jobexchange" with NOINDEX,NOFOLLOW pages; left to the page watcher. no known ATS signature on the careers pages T33: programmes/careers page watched. |
| 3 | Infineon | software | custom | yes | no known ATS signature on the careers pages; robots.txt disallows https://jobs.infineon.com/; registry URL failed, used https://www.infineon.com/careers |
| 3 | Siemens | software | custom | yes | no known ATS signature on the careers pages |

## Failed

| tier | company | category | ATS | Munich scraper | notes |
|---|---|---|---|---|---|
| 1 | Google | software | — | yes | careers pages unreachable, no API guess matched; robots.txt disallows https://www.google.com/about/careers/applications/jobs/results/ |
| 2 | Da Vinci Trading | quant_trading | — |  | careers pages unreachable, no API guess matched; fetch failed https://www.davincitrading.com/careers/: ConnectionError; render: Error |
| 3 | BMW Group | software | — |  | careers pages unreachable, no API guess matched; fetch failed https://www.bmwgroup.jobs/: ConnectionError; render timed out after 90s: https://www.bmwgroup.jobs/ |
| 3 | BNP Paribas | bank | — |  | careers pages unreachable, no API guess matched; HTTP 403 https://group.bnpparibas/en/careers |

## Verified, adapter not built yet

| tier | company | category | ATS | Munich scraper | notes |
|---|---|---|---|---|---|
| 1 | CedarDB | database | watch |  | T28: no job listings: 'Join the Team' is a mailto (contact@cedardb.com); watcher only (T33), https://cedardb.com/about/ T33: page watcher (no listing API; robots checked, daily). |

## All companies

| tier | company | status | ATS | identifiers | jobs |
|---|---|---|---|---|---|
| 1 | Apple | blocked | custom |  | — |
| 1 | Bloomberg | blocked | custom |  | — |
| 1 | Citadel | blocked | custom |  | — |
| 1 | Citadel Securities | blocked | custom |  | — |
| 1 | Google DeepMind | blocked | custom |  | — |
| 1 | Two Sigma | blocked | custom |  | — |
| 1 | Meta | custom_needed | custom |  | — |
| 1 | Google | failed | — |  | — |
| 1 | Amazon / AWS | verified | amazon | countries=['GBR', 'DEU', 'FRA', 'ESP', 'ITA', 'NLD', 'POL', 'IRL', 'LUX', 'BEL', 'SWE', 'AUT', 'CHE', 'CZE', 'DNK', 'FIN', 'NOR', 'PRT', 'ROU', 'HUN', 'GRC', 'BGR', 'SVK', 'SVN', 'HRV', 'EST', 'LVA', 'LTU'] | — |
| 1 | Anduril | verified | greenhouse | board_token=andurilindustries | 2602 |
| 1 | Anthropic | verified | greenhouse | board_token=anthropic | 654 |
| 1 | CedarDB | verified | watch | urls=['https://cedardb.com/about/'], selector=main, .footer__top | — |
| 1 | Celonis | verified | greenhouse | board_token=celonis | 235 |
| 1 | D. E. Shaw | verified | deshaw |  | 97 |
| 1 | DRW | verified | greenhouse | board_token=drweng | 149 |
| 1 | Databricks | verified | greenhouse | board_token=databricks | 858 |
| 1 | G-Research | verified | workday | host=gresearch.wd103.myworkdayjobs.com, tenant=gresearch, site=G-Research, facets=1 countries | 61 |
| 1 | Goldman Sachs | verified | goldman | countries=['Austria', 'Belgium', 'Bulgaria', 'Croatia', 'Cyprus', 'Czech Republic', 'Denmark', 'Estonia', 'Finland', 'France', 'Germany', 'Greece', 'Hungary', 'Ireland', 'Italy', 'Latvia', 'Lithuania', 'Luxembourg', 'Malta', 'Netherlands', 'Poland', 'Portugal', 'Romania', 'Slovakia', 'Slovenia', 'Spain', 'Sweden', 'United Kingdom', 'Switzerland', 'Norway', 'Iceland', 'Liechtenstein', 'Serbia'] | 224 |
| 1 | Helsing | verified | greenhouse | board_token=helsing | 173 |
| 1 | Hudson River Trading | verified | greenhouse | board_token=wehrtyou | 86 |
| 1 | IMC Trading | verified | greenhouse | board_token=imc | 143 |
| 1 | Isar Aerospace | verified | greenhouse | board_token=isaraerospace | 140 |
| 1 | JPMorgan Chase | verified | oracle | host=jpmc.fa.oraclecloud.com, site_number=CX_1001 | 6499 |
| 1 | Jane Street | verified | greenhouse | board_token=janestreet | 222 |
| 1 | Jump Trading | verified | greenhouse | board_token=jumptrading | 83 |
| 1 | Microsoft | verified | eightfold | host=apply.careers.microsoft.com, domain=microsoft.com, locations=['Austria', 'Belgium', 'Bulgaria', 'Croatia', 'Cyprus', 'Czech Republic', 'Denmark', 'Estonia', 'Finland', 'France', 'Germany', 'Greece', 'Hungary', 'Iceland', 'Ireland', 'Italy', 'Latvia', 'Liechtenstein', 'Lithuania', 'Luxembourg', 'Malta', 'Netherlands', 'Norway', 'Poland', 'Portugal', 'Romania', 'Serbia', 'Slovakia', 'Slovenia', 'Spain', 'Sweden', 'Switzerland', 'United Kingdom'] | 2148 |
| 1 | Mistral AI | verified | ashby | org=mistral.ai | 285 |
| 1 | MongoDB | verified | greenhouse | board_token=mongodb | 428 |
| 1 | Morgan Stanley | verified | eightfold | host=morganstanley.eightfold.ai, domain=morganstanley.com, locations=['United Kingdom', 'Germany', 'Hungary', 'France', 'Ireland'] | 80 |
| 1 | NVIDIA | verified | eightfold | host=jobs.nvidia.com, domain=nvidia.com, locations=['Austria', 'Belgium', 'Bulgaria', 'Croatia', 'Cyprus', 'Czech Republic', 'Denmark', 'Estonia', 'Finland', 'France', 'Germany', 'Greece', 'Hungary', 'Iceland', 'Ireland', 'Italy', 'Latvia', 'Liechtenstein', 'Lithuania', 'Luxembourg', 'Malta', 'Netherlands', 'Norway', 'Poland', 'Portugal', 'Romania', 'Serbia', 'Slovakia', 'Slovenia', 'Spain', 'Sweden', 'Switzerland', 'United Kingdom'] | 116 |
| 1 | OpenAI | verified | ashby | org=openai | 885 |
| 1 | Optiver | verified | greenhouse | board_token=optiverus | 147 |
| 1 | Palantir | verified | lever | site=palantir | 100+ |
| 1 | Quantum Systems | verified | recruitee | subdomain=quantumsystemsgmbh | 217 |
| 1 | Qube Research & Technologies | verified | greenhouse | board_token=quberesearchandtechnologies | 208 |
| 1 | Snowflake | verified | ashby | org=snowflake | 396 |
| 1 | Stripe | verified | greenhouse | board_token=stripe | 756 |
| 1 | Susquehanna (SIG) | verified | icims | host=careers.sig.com | 269 |
| 1 | Tower Research Capital | verified | greenhouse | board_token=towerresearchcapital | 91 |
| 1 | XTX Markets | verified | greenhouse | board_token=xtxmarketstechnologies | 7 |
| 2 | Revolut | blocked | custom |  | — |
| 2 | Marshall Wace | custom_needed | custom |  | — |
| 2 | Millennium | custom_needed | custom |  | — |
| 2 | Personio | custom_needed | custom |  | — |
| 2 | Rohde & Schwarz | custom_needed | custom |  | — |
| 2 | Da Vinci Trading | failed | — |  | — |
| 2 | ARX Robotics | verified | greenhouse | board_token=arxroboticsgmbh | 43 |
| 2 | Adyen | verified | greenhouse | board_token=adyen | 248 |
| 2 | Airbus Defence and Space | verified | workday | host=ag.wd3.myworkdayjobs.com, tenant=ag, site=Airbus, search_texts=[''], facets=18 countries | 2000 |
| 2 | Arm | verified | talentbrew | host=careers.arm.com, org_id=33099, countries={'United Kingdom': 2635167, 'France': 3017382, 'Hungary': 719819, 'Sweden': 2661886, 'Ireland': 2963597, 'Germany': 2921044, 'Norway': 3144096} | 161 |
| 2 | BAE Systems | verified | bae |  | 33 |
| 2 | Bank of America | verified | bofa |  | 2085 |
| 2 | Barclays | verified | workday | host=barclays.wd3.myworkdayjobs.com, tenant=barclays, site=External_Career_Site_Barclays, search_texts=[''], region_prefiltered=False, facets=3 countries | 464 |
| 2 | Black Forest Labs | verified | ashby | org=black-forest-labs | 21 |
| 2 | BlackRock | verified | workday | host=blackrock.wd1.myworkdayjobs.com, tenant=blackrock, site=BlackRock_Professional, facets=5 countries | 247 |
| 2 | Booking.com | verified | icims | host=jobs.booking.com | 120 |
| 2 | Capital Fund Management (CFM) | verified | successfactors | host=jobs.cfm.com | 21 |
| 2 | Checkout.com | verified | ashby | org=checkout.com | 163 |
| 2 | Citi | verified | eightfold | host=citi.eightfold.ai, domain=citi.com | 2982 |
| 2 | ClickHouse | verified | ashby | org=clickhouse | 215 |
| 2 | Cloudflare | verified | greenhouse | board_token=cloudflare | 537 |
| 2 | Cohere | verified | ashby | org=cohere | 113 |
| 2 | Datadog | verified | greenhouse | board_token=datadog | 390 |
| 2 | DeepL | verified | ashby | org=DeepL | 9 |
| 2 | Deutsche Bank | verified | beesite | tenant=deutschebank, job_url=https://careers.db.com/professionals/search-roles/#/professional/job/{id} | 1916 |
| 2 | Deutsche Börse / Eurex | verified | jobshop | host=careers.deutsche-boerse.com | 145 |
| 2 | DuckDB Labs | verified | html | url=https://ducklabs.com/careers, region_prefiltered=True, pattern=<a[^>]*href="(?P<url>[^"]*/jobs/(?P<id>[a-z0-9_]+)\.html)"[^>]*>(?P<title>[^<]+)</a> | 3 |
| 2 | Elastic | verified | greenhouse | board_token=elastic | 362 |
| 2 | ElevenLabs | verified | ashby | org=elevenlabs | 95 |
| 2 | Exasol | verified | teamtailor | subdomain=exasol | 7 |
| 2 | Five Rings | verified | greenhouse | board_token=fiveringsllc | 22 |
| 2 | Flow Traders | verified | greenhouse | board_token=flowtraders | 45 |
| 2 | HSBC | verified | eightfold | host=portal.careers.hsbc.com, domain=hsbc.com, api=apply_v2, locations=['United Kingdom', 'Germany', 'France', 'Switzerland', 'Ireland', 'Poland', 'Netherlands', 'Luxembourg', 'Belgium', 'Malta', 'Italy', 'Spain', 'Greece', 'Czech Republic', 'Austria', 'Sweden'] | 147 |
| 2 | Hensoldt | verified | successfactors | host=jobs.hensoldt.net | 481 |
| 2 | Hugging Face | verified | workable | account=huggingface | 7 |
| 2 | JetBrains | verified | greenhouse | board_token=jetbrains | 3 |
| 2 | Klarna | verified | sitemap | sitemap=https://jobs.deel.com/klarna/sitemap.xml, match=/klarna/job-details/([0-9a-f-]{36})/ | 91 |
| 2 | LSEG | verified | workday | host=lseg.wd3.myworkdayjobs.com, tenant=lseg, site=Careers, search_texts=['internship', 'graduate', 'student', 'apprentice', 'trainee'], facets=12 countries | 681 |
| 2 | LSEG | verified | workday | host=lseg.wd3.myworkdayjobs.com, tenant=lseg, site=Graduate_Careers, search_texts=[''], facets=12 countries | 2 |
| 2 | Lockheed Martin UK | verified | eightfold | host=lockheedmartin.eightfold.ai, domain=lockheedmartin.com, locations=['United Kingdom', 'Germany', 'Poland', 'Belgium', 'Italy'] | 88 |
| 2 | MBDA | verified | workday | host=mbda.wd3.myworkdayjobs.com, tenant=mbda, site=MBDA-Italy, facets=1 countries | 312 |
| 2 | Mako Trading | verified | greenhouse | board_token=mako | 3 |
| 2 | Man Group (AHL) | verified | greenhouse | board_token=mangroup | 62 |
| 2 | Maven Securities | verified | greenhouse | board_token=mavensecuritiesholdingltd | 32 |
| 2 | Monzo | verified | greenhouse | board_token=monzo | 65 |
| 2 | Neo4j | verified | greenhouse | board_token=neo4j | 62 |
| 2 | Oracle | verified | oracle | host=eeho.fa.us2.oraclecloud.com, site_number=CX_45001, location_ids=[300000000106698, 300000000106800, 300000000106809, 300000000106842, 300000000106803, 300000000106938, 300000000149130, 300000000149184, 300000000149199, 300000000106863, 300000000149133] | 138 |
| 2 | Point72 / Cubist | verified | greenhouse | board_token=point72 | 205 |
| 2 | Quadrature Capital | verified | greenhouse | board_token=quadraturecapital | 3 |
| 2 | SAP | verified | smartrecruiters | company_identifier=SAPITBusinessSysteme | — |
| 2 | Salesforce / Tableau (Hyper) | verified | workday | host=salesforce.wd12.myworkdayjobs.com, tenant=salesforce, site=External_Career_Site, facets=31 countries | 1544 |
| 2 | Scalable Capital | verified | smartrecruiters | company_identifier=ScalableGmbH | 116 |
| 2 | Spotify | verified | lever | site=spotify | 100+ |
| 2 | Squarepoint Capital | verified | greenhouse | board_token=squarepointcapital | 88 |
| 2 | Stark Defence | verified | greenhouse | board_token=skdse | 206 |
| 2 | Synthesia | verified | ashby | org=synthesia | 21 |
| 2 | The Exploration Company | verified | ashby | org=the-exploration-company | 123 |
| 2 | Trade Republic | verified | greenhouse | board_token=traderepublicbank | 36 |
| 2 | UBS | verified | brassring | host=jobs.ubs.com, partner_id=25008, links=[[5012, 15231], [5131, 15232]] | 623 |
| 2 | Uber | verified | oracle | host=iaziqy.fa.ocs.oraclecloud.com, site_number=UberCareers | 906 |
| 2 | Virtu Financial | verified | greenhouse | board_token=virtu | 45 |
| 2 | Wayve | verified | ashby | org=wayve | 146 |
| 2 | Wise | verified | smartrecruiters | company_identifier=Wise | 399 |
| 2 | Zalando | verified | html | url=https://jobs.zalando.com/en/jobs, page_param=page, region_prefiltered=True, pattern=<a href="(?P<url>/en/jobs/(?P<id>\d+)[^"]*)"><article.*?<h2[^>]*>(?P<title>.*?)</h2>.*?<p[^>]*>(?P<department>.*?)</p>.*?<p class="inline-block[^"]*">(?P<location>.*?)</p> | 160 |
| 3 | NatWest | blocked | custom |  | — |
| 3 | Rabobank | blocked | custom |  | — |
| 3 | Balyasny | custom_needed | custom |  | — |
| 3 | IABG | custom_needed | custom |  | — |
| 3 | Infineon | custom_needed | custom |  | — |
| 3 | Siemens | custom_needed | custom |  | — |
| 3 | BMW Group | failed | — |  | — |
| 3 | BNP Paribas | failed | — |  | — |
| 3 | ABN AMRO | verified | sitemap | sitemap=https://www.werkenbijabnamro.nl/sitemap.vacancy.xml, match=/vacature/(\d+)/ | 114 |
| 3 | Agile Robots | verified | greenhouse | board_token=agilerobotsse | 71 |
| 3 | Aiven | verified | html | url=https://aiven.io/careers/job, pattern=<a\b[^>]*href="(?P<url>https://careers\.aiven\.io/openings/(?P<id>\d+))"[^>]*>.*?<p[^>]*>(?P<title>.*?)</p>.*?<p[^>]*>(?P<location>.*?)</p> | 45 |
| 3 | Aleph Alpha | verified | ashby | org=AlephAlpha | 8 |
| 3 | Allianz | verified | phenom | host=careers.allianz.com, countries=['Austria', 'Belgium', 'Bulgaria', 'Croatia', 'Czech Republic', 'Denmark', 'France', 'Germany', 'Greece', 'Hungary', 'Ireland', 'Italy', 'Netherlands', 'Poland', 'Portugal', 'Romania', 'Slovakia', 'Spain', 'Sweden', 'Switzerland', 'United Kingdom'] | 1112 |
| 3 | Auterion | verified | greenhouse | board_token=auterion | 28 |
| 3 | Comand AI | verified | ashby | org=comand-ai | 12 |
| 3 | Commerzbank | verified | beesite | api=https://api-jobs.commerzbank.com, endpoints=['search'], job_url=https://jobs.commerzbank.com/index.php?ac=jobad&id={id} | 392 |
| 3 | Delivery Hero | verified | smartrecruiters | company_identifier=DeliveryHero | 789 |
| 3 | Diehl Defence | verified | html | url=https://new.diehl.com/career/en/vacancy/search-result, params={'d': '3', 'co[]': 'DE'}, page_param=p, country=Germany, pattern=<a href="(?P<url>/career/en/jobs-application/job-offers/vacancies/(?P<id>[^"]+))">\s*<div class="title-block">.*?<h3[^>]*>(?P<title>.*?)</h3>.*?(?:class="function">.*?<span>(?P<department>[^<]*)</span>.*?)?(?:class="city">.*?<span>(?P<location>[^<]*)</span>.*?)?</a> | 320 |
| 3 | Euronext | verified | workday | host=hrhub.wd3.myworkdayjobs.com, tenant=hrhub, site=Euronext_Career_Page, facets=12 countries | 108 |
| 3 | Fidelity International | verified | workday | host=fil.wd3.myworkdayjobs.com, tenant=fil, site=001, facets=6 countries | 57 |
| 3 | Flix | verified | greenhouse | board_token=flix | 172 |
| 3 | GSA Capital | verified | greenhouse | board_token=gsacapital | 10 |
| 3 | GetYourGuide | verified | ashby | org=getyourguide | 73 |
| 3 | Grafana Labs | verified | greenhouse | board_token=grafanalabs | 137 |
| 3 | IBM | verified | ibm | countries=['Austria', 'Belgium', 'Bulgaria', 'Croatia', 'Cyprus', 'Czech Republic', 'Denmark', 'Estonia', 'Finland', 'France', 'Germany', 'Greece', 'Hungary', 'Iceland', 'Ireland', 'Italy', 'Latvia', 'Liechtenstein', 'Lithuania', 'Luxembourg', 'Malta', 'Netherlands', 'Norway', 'Poland', 'Portugal', 'Romania', 'Serbia', 'Slovakia', 'Slovenia', 'Spain', 'Sweden', 'Switzerland', 'United Kingdom'] | — |
| 3 | ING | verified | talentbrew | host=careers.ing.com, org_id=2618, lang=en, countries={'Poland': 798544, 'Belgium': 2802361, 'Romania': 798549, 'Netherlands': 2750405, 'Germany': 2921044, 'Spain': 2510769, 'Luxembourg': 2960313, 'Italy': 3175395, 'Slovakia': 3057568, 'United Kingdom': 2635167, 'Hungary': 719819, 'Switzerland': 2658434, 'France': 3017382} | 411 |
| 3 | KNDS Deutschland | verified | successfactors | host=jobs.knds.de, country=DE | 284 |
| 3 | KNDS UK | verified | teamtailor | subdomain=kndsuk | 14 |
| 3 | King | verified | workday | host=xboxgaming.wd1.myworkdayjobs.com, tenant=xboxgaming, site=King_External_Careers, search_texts=[''] | 6 |
| 3 | Leonardo | verified | workday | host=leonardocompany.wd3.myworkdayjobs.com, tenant=leonardocompany, site=LeonardoCareerSite, facets=7 countries | 824 |
| 3 | Lloyds Banking Group | verified | workday | host=lbg.wd3.myworkdayjobs.com, tenant=lbg, site=lbg_Careers | 111 |
| 3 | Miro | verified | ashby | org=miro | 13 |
| 3 | Munich Re | verified | talentbrew | host=careers.munichre.com, org_id=3167, paths=['/en/category/apprenticeship-and-dual-study-program-jobs/3167/32316416/1', '/en/category/claims-and-underwriting-jobs/3167/32283264/1', '/en/category/information-technology-jobs/3167/32278592/1', '/en/category/actuarial-and-risk-management-jobs/3167/32283136/1', '/en/category/engineering-and-inspection-jobs/3167/32278464/1', '/en/category/finance-accounting-and-controlling-jobs/3167/32283200/1', '/en/category/audit-compliance-and-legal-jobs/3167/32283328/1', '/en/category/sales-salaried-jobs/3167/32284096/1', '/en/category/operations-and-product-management-jobs/3167/32283648/1', '/en/category/human-resources-jobs/3167/32276928/1', '/en/category/data-bi-and-analytics-jobs/3167/32283584/1', '/en/category/business-strategy-and-consulting-jobs/3167/32283456/1', '/en/category/services-and-support-functions-jobs/3167/32304576/1', '/en/category/sales-jobs/3167/32279104/1', '/en/category/client-and-customer-management-jobs/3167/32283072/1', '/en/category/marketing-and-communications-jobs/3167/32278656/1', '/en/category/asset-and-investment-management-jobs/3167/32283520/1', '/en/category/real-estate-jobs/3167/32283712/1', '/en/category/procurement-jobs/3167/32282176/1', '/en/category/ausbildung-u-duales-studium-jobs/3167/32437312/1', '/en/category/pensions-jobs/3167/32317824/1', '/en/category/product-management-jobs/3167/32328512/1'] | 622 |
| 3 | N26 | verified | greenhouse | board_token=n26 | 28 |
| 3 | Nomura | verified | html | url=https://nomuracampus.tal.net/vx/candidate/jobboard/vacancy/1/adv/, pattern=<a class="subject" href="(?P<url>[^"]*/opp/(?P<id>\d+)-[^"]*)">(?P<title>.*?)</a>\s*</td>\s*<td[^>]*>(?P<location>.*?)</td> | 14 |
| 3 | OHB | verified | cornerstone | corp=career-ohb, site_id=4 | 267 |
| 3 | Ocado Technology | verified | greenhouse | board_token=ocadogroup | 62 |
| 3 | Parloa | verified | ashby | org=parloa | 42 |
| 3 | Polars | verified | recruitee | subdomain=polars | 1 |
| 3 | QinetiQ | verified | successfactors | host=careers.qinetiq.com | 180 |
| 3 | QuestDB | verified | gem | board=questdb-com | 3 |
| 3 | Rheinmetall | verified | rheinmetall |  | 203 |
| 3 | Rolls-Royce | verified | rollsroyce |  | 687 |
| 3 | Saab | verified | saab |  | 501 |
| 3 | Schonfeld | verified | greenhouse | board_token=schonfeld | 64 |
| 3 | Société Générale | verified | sgcareers | host=careers.societegenerale.com | 1056 |
| 3 | State Street | verified | workday | host=statestreet.wd1.myworkdayjobs.com, tenant=statestreet, site=Global | 933 |
| 3 | Tekever | verified | teamtailor | host=careers.tekever.com | 125 |
| 3 | Thales | verified | smartrecruiters | company_identifier=Thales | 2 |
| 3 | Tinybird | verified | lever | site=tinybird | 1 |
| 3 | Wintermute | verified | lever | site=wintermute-trading | 20 |
| 3 | Winton | verified | greenhouse | board_token=winton | 9 |
| 3 | n8n | verified | ashby | org=n8n | 82 |
