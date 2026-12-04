# ATS discovery report — 2026-12-04T16:10:46Z

156 companies (+1 covered by another entry).

| status | count |
|---|---|
| verified | 77 |
| custom_needed | 70 |
| failed | 5 |
| unverified | 4 |

| ATS (verified + unverified) | count |
|---|---|
| greenhouse | 40 |
| ashby | 18 |
| workday | 9 |
| smartrecruiters | 4 |
| lever | 3 |
| eightfold | 3 |
| oracle | 2 |
| teamtailor | 1 |
| recruitee | 1 |

| tier | verified | unverified | custom_needed | failed | other |
|---|---|---|---|---|---|
| 1 | 20 | 1 | 17 | 2 | 0 |
| 2 | 35 | 2 | 26 | 1 | 0 |
| 3 | 22 | 1 | 27 | 2 | 0 |

- Tier 1: 20/40 verified with a built adapter (50%)
- Tier 2: 35/64 verified with a built adapter (54%)
- Tier 3: 21/52 verified with a built adapter (40%)
- **Tier 1+2: 55/104 (52%)**

## Check: verified but tiny board (< 5 jobs) — may be a subsidiary / regional board, not the main one

- tier 2 **JetBrains**: greenhouse board_token=jetbrains — 3 jobs
- tier 2 **Mako Trading**: greenhouse board_token=mako — 3 jobs
- tier 2 **Quadrature Capital**: greenhouse board_token=quadraturecapital — 3 jobs
- tier 3 **Polars**: recruitee subdomain=polars — 1 jobs
- tier 3 **Thales**: smartrecruiters company_identifier=Thales — 2 jobs

## Needs a custom scraper / adapter

| tier | company | category | ATS | Munich scraper | notes |
|---|---|---|---|---|---|
| 1 | Amazon / AWS | software | custom | yes | no known ATS signature on the careers pages; unconfirmed slug guesses (not used): personio:amazon (3 jobs) |
| 1 | Apple | software | custom | yes | no known ATS signature on the careers pages |
| 1 | Bloomberg | exchange_fintech | custom |  | no known ATS signature on the careers pages; HTTP 403 https://www.bloomberg.com/company/careers/ |
| 1 | CedarDB | database | custom |  | no known ATS signature on the careers pages; HTTP 404 https://cedardb.com/jobs/; registry URL failed, used https://cedardb.com/ |
| 1 | Citadel | quant_trading | custom |  | no known ATS signature on the careers pages; HTTP 403 https://www.citadel.com/careers/open-opportunities/ |
| 1 | Citadel Securities | quant_trading | custom |  | no known ATS signature on the careers pages; HTTP 403 https://www.citadelsecurities.com/careers/open-opportunities/ |
| 1 | D. E. Shaw | quant_trading | custom |  | no known ATS signature on the careers pages |
| 1 | G-Research | quant_trading | custom |  | no known ATS signature on the careers pages |
| 1 | Goldman Sachs | bank | avature |  | avature detected (no generic adapter) |
| 1 | Google DeepMind | ai_lab | custom |  | no known ATS signature on the careers pages |
| 1 | Meta | software | custom | yes | no known ATS signature on the careers pages; HTTP 400 https://www.metacareers.com/jobs; recruitee:meta belongs to 'Addis Ababa University', not this company |
| 1 | Morgan Stanley | bank | custom |  | no known ATS signature on the careers pages; HTTP 404 https://www.morganstanley.com/careers/; HTTP 404 https://www.morganstanley.com/careers/students-graduates; registry URL failed, used https://www.morganstanley.com/car |
| 1 | NVIDIA | software | custom |  | no known ATS signature on the careers pages |
| 1 | Optiver | quant_trading | custom |  | no known ATS signature on the careers pages |
| 1 | Quantum Systems | defense | custom |  | no known ATS signature on the careers pages; HTTP 403 https://quantum-systems.com/careers/; unconfirmed slug guesses (not used): ashby:quantum (20 jobs) |
| 1 | Susquehanna (SIG) | quant_trading | icims |  | icims detected (no generic adapter) |
| 1 | Two Sigma | quant_trading | custom |  | no known ATS signature on the careers pages |
| 2 | Arm | software | icims |  | icims detected (no generic adapter) |
| 2 | BAE Systems | defense | custom |  | no known ATS signature on the careers pages; HTTP 403 https://www.baesystems.com/en/careers |
| 2 | Bank of America | bank | avature |  | avature detected (no generic adapter) |
| 2 | Booking.com | software | icims |  | icims detected (no generic adapter) |
| 2 | Capital Fund Management (CFM) | quant_trading | successfactors |  | successfactors detected (no generic adapter); HTTP 404 https://www.cfm.com/careers/; registry URL failed, used https://www.cfm.com/join-us |
| 2 | Confluent | database | custom |  | no known ATS signature on the careers pages |
| 2 | Deutsche Bank | bank | beesite |  | beesite detected (no generic adapter) |
| 2 | Deutsche Börse / Eurex | exchange_fintech | successfactors |  | successfactors detected (no generic adapter) |
| 2 | DuckDB Labs | database | custom |  | no known ATS signature on the careers pages |
| 2 | Exasol | database | custom |  | no known ATS signature on the careers pages |
| 2 | HSBC | bank | custom |  | no known ATS signature on the careers pages |
| 2 | Hensoldt | defense | successfactors |  | successfactors detected (no generic adapter); HTTP 404 https://www.hensoldt.net/careers/; registry URL failed, used https://www.hensoldt.net/career |
| 2 | Hugging Face | ai_lab | custom |  | no known ATS signature on the careers pages |
| 2 | Klarna | exchange_fintech | custom |  | no known ATS signature on the careers pages |
| 2 | LSEG | exchange_fintech | custom |  | no known ATS signature on the careers pages |
| 2 | Marshall Wace | quant_trading | custom |  | no known ATS signature on the careers pages; HTTP 404 https://www.mwam.com/careers/; registry URL failed, used https://www.mwam.com/join-us |
| 2 | Millennium | quant_trading | custom |  | no known ATS signature on the careers pages; eightfold {'host': 'mlp.eightfold.ai', 'domain': 'mlp.com'} probe failed: HTTPError: 403 Client Error: FORBIDDEN for url: https://mlp.eightfold.ai/api/pcsx/search?do; eightfol |
| 2 | Oracle | database | custom |  | no known ATS signature on the careers pages |
| 2 | Personio | software | custom | yes | no known ATS signature on the careers pages; HTTP 429 https://www.personio.com/about-personio/careers/; recruitee:personio belongs to 'FD Sandbox', not this company; unconfirmed slug guesses (not used): personio:personio |
| 2 | Revolut | exchange_fintech | custom |  | no known ATS signature on the careers pages; HTTP 403 https://www.revolut.com/careers/ |
| 2 | Rohde & Schwarz | defense | custom | yes | no known ATS signature on the careers pages |
| 2 | SAP | software | custom | yes | no known ATS signature on the careers pages; HTTP 403 https://jobs.sap.com/ |
| 2 | Stark Defence | defense | custom |  | no known ATS signature on the careers pages |
| 2 | Trade Republic | exchange_fintech | custom |  | no known ATS signature on the careers pages |
| 2 | UBS | bank | custom |  | no known ATS signature on the careers pages; HTTP 403 https://www.ubs.com/global/en/careers.html; HTTP 403 https://www.ubs.com/global/en/careers/early-careers.html |
| 2 | Zalando | software | custom |  | no known ATS signature on the careers pages |
| 3 | ABN AMRO | bank | custom |  | no known ATS signature on the careers pages |
| 3 | Agile Robots | software | custom |  | no known ATS signature on the careers pages; personio {'subdomain': 'agile-robots-se', 'tld': 'de'} probe failed: HTTPError: 404 Client Error: Not Found for url: https://agile-robots-se.jobs.personio.com/x |
| 3 | Aiven | database | custom |  | no known ATS signature on the careers pages |
| 3 | Allianz | software | phenom |  | phenom, successfactors detected (no generic adapter) |
| 3 | Balyasny | quant_trading | custom |  | no known ATS signature on the careers pages |
| 3 | Commerzbank | bank | custom |  | no known ATS signature on the careers pages |
| 3 | Diehl Defence | defense | custom |  | no known ATS signature on the careers pages |
| 3 | Euronext | exchange_fintech | custom |  | no known ATS signature on the careers pages |
| 3 | IABG | defense | custom |  | no known ATS signature on the careers pages |
| 3 | IBM | software | custom | yes | no known ATS signature on the careers pages |
| 3 | ING | bank | custom |  | no known ATS signature on the careers pages |
| 3 | Infineon | software | custom | yes | no known ATS signature on the careers pages; robots.txt disallows https://jobs.infineon.com/; registry URL failed, used https://www.infineon.com/careers |
| 3 | King | software | phenom |  | phenom detected (no generic adapter); eightfold {'host': 'activision.eightfold.ai', 'domain': 'king.com'} probe failed: HTTPError: 404 Client Error: NOT FOUND for url: https://activision.eightfold.ai/api/pcsx/se |
| 3 | Munich Re | software | custom |  | no known ATS signature on the careers pages; HTTP 404 https://www.munichre.com/en/company/careers.html; registry URL failed, used https://www.munichre.com/careers |
| 3 | NatWest | bank | custom |  | no known ATS signature on the careers pages; HTTP 403 https://jobs.natwestgroup.com/; registry URL failed, used https://www.natwestgroup.com/ |
| 3 | Nomura | bank | custom |  | no known ATS signature on the careers pages |
| 3 | OHB | defense | custom |  | no known ATS signature on the careers pages; HTTP 404 https://www.ohb.de/en/careers; registry URL failed, used https://www.ohb.de/career |
| 3 | QinetiQ | defense | successfactors |  | successfactors detected (no generic adapter) |
| 3 | QuestDB | database | custom |  | no known ATS signature on the careers pages |
| 3 | Rabobank | bank | custom |  | no known ATS signature on the careers pages; HTTP 403 https://rabobank.jobs/ |
| 3 | Rheinmetall | defense | custom |  | no known ATS signature on the careers pages |
| 3 | Rolls-Royce | defense | custom |  | no known ATS signature on the careers pages |
| 3 | Saab | defense | custom |  | no known ATS signature on the careers pages; HTTP 404 https://www.saab.com/careers; registry URL failed, used https://www.saab.com/career |
| 3 | Siemens | software | custom | yes | no known ATS signature on the careers pages |
| 3 | Société Générale | bank | taleo |  | taleo detected (no generic adapter) |
| 3 | Tekever | defense | custom |  | no known ATS signature on the careers pages; HTTP 404 https://www.tekever.com/careers/; registry URL failed, used https://www.tekever.com/ |
| 3 | Tinybird | database | custom |  | no known ATS signature on the careers pages; unconfirmed slug guesses (not used): lever:tinybird (1 jobs) |

## Failed

| tier | company | category | ATS | Munich scraper | notes |
|---|---|---|---|---|---|
| 1 | Google | software | — | yes | careers pages unreachable, no API guess matched; robots.txt disallows https://www.google.com/about/careers/applications/jobs/results/ |
| 1 | Qube Research & Technologies | quant_trading | — |  | careers pages unreachable, no API guess matched; fetch failed https://www.qube-rt.com/careers: ConnectionError; render: Error |
| 2 | Da Vinci Trading | quant_trading | — |  | careers pages unreachable, no API guess matched; fetch failed https://www.davincitrading.com/careers/: ConnectionError; render: Error |
| 3 | BMW Group | software | — |  | careers pages unreachable, no API guess matched; fetch failed https://www.bmwgroup.jobs/: ConnectionError; render timed out after 90s: https://www.bmwgroup.jobs/ |
| 3 | BNP Paribas | bank | — |  | careers pages unreachable, no API guess matched; HTTP 403 https://group.bnpparibas/en/careers |

## Unverified (API works, identifier guessed — please confirm)

| tier | company | category | ATS | Munich scraper | notes |
|---|---|---|---|---|---|
| 1 | Microsoft | software | eightfold | yes | eightfold via hint: 2148 jobs |
| 2 | BlackRock | bank | workday |  | workday via hint: 248 jobs; Europe country facets captured |
| 2 | Salesforce / Tableau (Hyper) | database | workday |  | workday via hint, probe failed (HTTPError 429) - re-run with --only; HTTP 403 https://careers.salesforce.com/; workday {'host': 'salesforce.wd12.myworkdayjobs.com', 'tenant': 'salesforce', 'site': 'External_Career_Site'} |
| 3 | State Street | bank | workday |  | workday via page, probe failed (HTTPError 429) - re-run with --only; workday {'host': 'statestreet.wd1.myworkdayjobs.com', 'tenant': 'statestreet', 'site': 'Global'} probe failed: HTTPError: 429 Client Error: Too Many Re |

## Verified, adapter not built yet

| tier | company | category | ATS | Munich scraper | notes |
|---|---|---|---|---|---|
| 3 | KNDS Deutschland | defense | teamtailor |  | teamtailor via page: 14 jobs; adapter not built yet |

## All companies

| tier | company | status | ATS | identifiers | jobs |
|---|---|---|---|---|---|
| 1 | Amazon / AWS | custom_needed | custom |  | — |
| 1 | Apple | custom_needed | custom |  | — |
| 1 | Bloomberg | custom_needed | custom |  | — |
| 1 | CedarDB | custom_needed | custom |  | — |
| 1 | Citadel | custom_needed | custom |  | — |
| 1 | Citadel Securities | custom_needed | custom |  | — |
| 1 | D. E. Shaw | custom_needed | custom |  | — |
| 1 | G-Research | custom_needed | custom |  | — |
| 1 | Goldman Sachs | custom_needed | avature |  | — |
| 1 | Google DeepMind | custom_needed | custom |  | — |
| 1 | Meta | custom_needed | custom |  | — |
| 1 | Morgan Stanley | custom_needed | custom |  | — |
| 1 | NVIDIA | custom_needed | custom |  | — |
| 1 | Optiver | custom_needed | custom |  | — |
| 1 | Quantum Systems | custom_needed | custom |  | — |
| 1 | Susquehanna (SIG) | custom_needed | icims |  | — |
| 1 | Two Sigma | custom_needed | custom |  | — |
| 1 | Google | failed | — |  | — |
| 1 | Qube Research & Technologies | failed | — |  | — |
| 1 | Microsoft | unverified | eightfold | host=apply.careers.microsoft.com, domain=microsoft.com | 2148 |
| 1 | Anduril | verified | greenhouse | board_token=andurilindustries | 2602 |
| 1 | Anthropic | verified | greenhouse | board_token=anthropic | 654 |
| 1 | Celonis | verified | greenhouse | board_token=celonis | 235 |
| 1 | DRW | verified | greenhouse | board_token=drweng | 149 |
| 1 | Databricks | verified | greenhouse | board_token=databricks | 858 |
| 1 | Helsing | verified | greenhouse | board_token=helsing | 173 |
| 1 | Hudson River Trading | verified | greenhouse | board_token=wehrtyou | 86 |
| 1 | IMC Trading | verified | greenhouse | board_token=imc | 143 |
| 1 | Isar Aerospace | verified | greenhouse | board_token=isaraerospace | 140 |
| 1 | JPMorgan Chase | verified | oracle | host=jpmc.fa.oraclecloud.com, site_number=CX_1001 | 6499 |
| 1 | Jane Street | verified | greenhouse | board_token=janestreet | 222 |
| 1 | Jump Trading | verified | greenhouse | board_token=jumptrading | 83 |
| 1 | Mistral AI | verified | ashby | org=mistral.ai | 285 |
| 1 | MongoDB | verified | greenhouse | board_token=mongodb | 428 |
| 1 | OpenAI | verified | ashby | org=openai | 885 |
| 1 | Palantir | verified | lever | site=palantir | 100+ |
| 1 | Snowflake | verified | ashby | org=snowflake | 396 |
| 1 | Stripe | verified | greenhouse | board_token=stripe | 756 |
| 1 | Tower Research Capital | verified | greenhouse | board_token=towerresearchcapital | 91 |
| 1 | XTX Markets | verified | greenhouse | board_token=xtxmarketstechnologies | 7 |
| 2 | Arm | custom_needed | icims |  | — |
| 2 | BAE Systems | custom_needed | custom |  | — |
| 2 | Bank of America | custom_needed | avature |  | — |
| 2 | Booking.com | custom_needed | icims |  | — |
| 2 | Capital Fund Management (CFM) | custom_needed | successfactors |  | — |
| 2 | Confluent | custom_needed | custom |  | — |
| 2 | Deutsche Bank | custom_needed | beesite |  | — |
| 2 | Deutsche Börse / Eurex | custom_needed | successfactors |  | — |
| 2 | DuckDB Labs | custom_needed | custom |  | — |
| 2 | Exasol | custom_needed | custom |  | — |
| 2 | HSBC | custom_needed | custom |  | — |
| 2 | Hensoldt | custom_needed | successfactors |  | — |
| 2 | Hugging Face | custom_needed | custom |  | — |
| 2 | Klarna | custom_needed | custom |  | — |
| 2 | LSEG | custom_needed | custom |  | — |
| 2 | Marshall Wace | custom_needed | custom |  | — |
| 2 | Millennium | custom_needed | custom |  | — |
| 2 | Oracle | custom_needed | custom |  | — |
| 2 | Personio | custom_needed | custom |  | — |
| 2 | Revolut | custom_needed | custom |  | — |
| 2 | Rohde & Schwarz | custom_needed | custom |  | — |
| 2 | SAP | custom_needed | custom |  | — |
| 2 | Stark Defence | custom_needed | custom |  | — |
| 2 | Trade Republic | custom_needed | custom |  | — |
| 2 | UBS | custom_needed | custom |  | — |
| 2 | Zalando | custom_needed | custom |  | — |
| 2 | Da Vinci Trading | failed | — |  | — |
| 2 | BlackRock | unverified | workday | host=blackrock.wd1.myworkdayjobs.com, tenant=blackrock, site=BlackRock_Professional, facets=5 countries | 248 |
| 2 | Salesforce / Tableau (Hyper) | unverified | workday | host=salesforce.wd12.myworkdayjobs.com, tenant=salesforce, site=External_Career_Site | — |
| 2 | ARX Robotics | verified | greenhouse | board_token=arxroboticsgmbh | 43 |
| 2 | Adyen | verified | greenhouse | board_token=adyen | 248 |
| 2 | Airbus Defence and Space | verified | workday | host=ag.wd3.myworkdayjobs.com, tenant=ag, site=Airbus, facets=15 countries | 2000 |
| 2 | Barclays | verified | workday | host=barclays.wd3.myworkdayjobs.com, tenant=barclays, site=External_Career_Site_Barclays, facets=1 countries | 464 |
| 2 | Black Forest Labs | verified | ashby | org=black-forest-labs | 21 |
| 2 | Checkout.com | verified | ashby | org=checkout.com | 163 |
| 2 | Citi | verified | eightfold | host=citi.eightfold.ai, domain=citi.com | 2982 |
| 2 | ClickHouse | verified | ashby | org=clickhouse | 215 |
| 2 | Cloudflare | verified | greenhouse | board_token=cloudflare | 537 |
| 2 | Cohere | verified | ashby | org=cohere | 113 |
| 2 | Datadog | verified | greenhouse | board_token=datadog | 390 |
| 2 | DeepL | verified | ashby | org=DeepL | 9 |
| 2 | Elastic | verified | greenhouse | board_token=elastic | 362 |
| 2 | ElevenLabs | verified | ashby | org=elevenlabs | 95 |
| 2 | Five Rings | verified | greenhouse | board_token=fiveringsllc | 22 |
| 2 | Flow Traders | verified | greenhouse | board_token=flowtraders | 45 |
| 2 | JetBrains | verified | greenhouse | board_token=jetbrains | 3 |
| 2 | Lockheed Martin UK | verified | eightfold | host=lockheedmartin.eightfold.ai, domain=lockheedmartin.com | 6721 |
| 2 | MBDA | verified | workday | host=mbda.wd3.myworkdayjobs.com, tenant=mbda, site=MBDA-Italy, facets=1 countries | 312 |
| 2 | Mako Trading | verified | greenhouse | board_token=mako | 3 |
| 2 | Man Group (AHL) | verified | greenhouse | board_token=mangroup | 62 |
| 2 | Maven Securities | verified | greenhouse | board_token=mavensecuritiesholdingltd | 32 |
| 2 | Monzo | verified | greenhouse | board_token=monzo | 65 |
| 2 | Neo4j | verified | greenhouse | board_token=neo4j | 62 |
| 2 | Point72 / Cubist | verified | greenhouse | board_token=point72 | 205 |
| 2 | Quadrature Capital | verified | greenhouse | board_token=quadraturecapital | 3 |
| 2 | Scalable Capital | verified | smartrecruiters | company_identifier=ScalableGmbH | 116 |
| 2 | Spotify | verified | lever | site=spotify | 100+ |
| 2 | Squarepoint Capital | verified | greenhouse | board_token=squarepointcapital | 88 |
| 2 | Synthesia | verified | ashby | org=synthesia | 21 |
| 2 | The Exploration Company | verified | ashby | org=the-exploration-company | 123 |
| 2 | Uber | verified | oracle | host=iaziqy.fa.ocs.oraclecloud.com, site_number=UberCareers | 906 |
| 2 | Virtu Financial | verified | greenhouse | board_token=virtu | 45 |
| 2 | Wayve | verified | ashby | org=wayve | 146 |
| 2 | Wise | verified | smartrecruiters | company_identifier=Wise | 399 |
| 3 | ABN AMRO | custom_needed | custom |  | — |
| 3 | Agile Robots | custom_needed | custom |  | — |
| 3 | Aiven | custom_needed | custom |  | — |
| 3 | Allianz | custom_needed | phenom |  | — |
| 3 | Balyasny | custom_needed | custom |  | — |
| 3 | Commerzbank | custom_needed | custom |  | — |
| 3 | Diehl Defence | custom_needed | custom |  | — |
| 3 | Euronext | custom_needed | custom |  | — |
| 3 | IABG | custom_needed | custom |  | — |
| 3 | IBM | custom_needed | custom |  | — |
| 3 | ING | custom_needed | custom |  | — |
| 3 | Infineon | custom_needed | custom |  | — |
| 3 | King | custom_needed | phenom |  | — |
| 3 | Munich Re | custom_needed | custom |  | — |
| 3 | NatWest | custom_needed | custom |  | — |
| 3 | Nomura | custom_needed | custom |  | — |
| 3 | OHB | custom_needed | custom |  | — |
| 3 | QinetiQ | custom_needed | successfactors |  | — |
| 3 | QuestDB | custom_needed | custom |  | — |
| 3 | Rabobank | custom_needed | custom |  | — |
| 3 | Rheinmetall | custom_needed | custom |  | — |
| 3 | Rolls-Royce | custom_needed | custom |  | — |
| 3 | Saab | custom_needed | custom |  | — |
| 3 | Siemens | custom_needed | custom |  | — |
| 3 | Société Générale | custom_needed | taleo |  | — |
| 3 | Tekever | custom_needed | custom |  | — |
| 3 | Tinybird | custom_needed | custom |  | — |
| 3 | BMW Group | failed | — |  | — |
| 3 | BNP Paribas | failed | — |  | — |
| 3 | State Street | unverified | workday | host=statestreet.wd1.myworkdayjobs.com, tenant=statestreet, site=Global | — |
| 3 | Aleph Alpha | verified | ashby | org=AlephAlpha | 8 |
| 3 | Auterion | verified | greenhouse | board_token=auterion | 28 |
| 3 | Comand AI | verified | ashby | org=comand-ai | 12 |
| 3 | Delivery Hero | verified | smartrecruiters | company_identifier=DeliveryHero | 789 |
| 3 | Fidelity International | verified | workday | host=fil.wd3.myworkdayjobs.com, tenant=fil, site=001, facets=6 countries | 57 |
| 3 | Flix | verified | greenhouse | board_token=flix | 172 |
| 3 | GSA Capital | verified | greenhouse | board_token=gsacapital | 10 |
| 3 | GetYourGuide | verified | ashby | org=getyourguide | 73 |
| 3 | Grafana Labs | verified | greenhouse | board_token=grafanalabs | 137 |
| 3 | KNDS Deutschland | verified | teamtailor | subdomain=kndsuk | 14 |
| 3 | Leonardo | verified | workday | host=leonardocompany.wd3.myworkdayjobs.com, tenant=leonardocompany, site=LeonardoCareerSite, facets=7 countries | 824 |
| 3 | Lloyds Banking Group | verified | workday | host=lbg.wd3.myworkdayjobs.com, tenant=lbg, site=lbg_Careers | 111 |
| 3 | Miro | verified | ashby | org=miro | 13 |
| 3 | N26 | verified | greenhouse | board_token=n26 | 28 |
| 3 | Ocado Technology | verified | greenhouse | board_token=ocadogroup | 62 |
| 3 | Parloa | verified | ashby | org=parloa | 42 |
| 3 | Polars | verified | recruitee | subdomain=polars | 1 |
| 3 | Schonfeld | verified | greenhouse | board_token=schonfeld | 64 |
| 3 | Thales | verified | smartrecruiters | company_identifier=Thales | 2 |
| 3 | Wintermute | verified | lever | site=wintermute-trading | 20 |
| 3 | Winton | verified | greenhouse | board_token=winton | 9 |
| 3 | n8n | verified | ashby | org=n8n | 82 |
