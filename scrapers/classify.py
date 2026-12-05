"""Europe feed classifiers: pure functions over a JobPosting (+ its registry entry), no network.

seniority(): intern / working_student / placement / graduate / junior / experienced / unknown.
role_family(): software / data_ml / quant / hardware_embedded / security / it_infra / product /
research / controls_robotics / finance_business / engineering / other. classify(): both plus geo, remote, clearance, category, tier.

ponytail: keyword regexes, first match wins in a fixed order. Upgrade path if precision ever
matters more: per-language token lists + a scored match, or an LLM pass on `unknown` only.
"""
from __future__ import annotations

import re

from scrapers.base import JobPosting
from scrapers.geo import locate


def _rx(*terms: str) -> re.Pattern:
    return re.compile(r"(?<!\w)(?:" + "|".join(terms) + r")(?!\w)", re.I)


# --- seniority (title first, then description) ---------------------------------------------
_WORKING_STUDENT = _rx(r"werkstudent\w*", r"working[- ]students?", r"studentische[rn]? (?:hilfskraft|mitarbeiter\w*)",
                       r"student assistant", r"duales? studium", r"dual(?:er|es)? student\w*")
_INTERN = _rx(r"intern(?:ship)?s?", r"praktik(?:um|ant\w*)", r"pflichtpraktikum", r"(?:master|bachelor|abschluss)arbeit",
              r"(?:master'?s? |bachelor'?s? )?thesis", r"(?<!early )(?<!late )(?<!growth )(?<!early-)(?<!late-)stage",
              r"stagiaire?", r"stagista", r"tirocin(?:io|ante)", r"pr[aá]cticas", r"becari[oa]", r"stagiair\w*",
              r"afstudeer\w*", r"sta[żz](?:ysta\w*)?", r"praktykant\w*", r"praktyki", r"summer (?:analyst|associate|intern)",
              r"off[- ]?cycle", r"spring (?:week|insight)", r"insight (?:week|programme|program)",
              r"examensarbete\w*", r"exjobb\w*", r"praktik(?:plats)?", r"sommarjobb\w*", r"summer jobs?",
              r"harjoittelija\w*", r"kes[aä]ty[oö]\w*", r"diplomity[oö]\w*", r"opinn[aä]ytety[oö]\w*")
_PLACEMENT = _rx(r"(?:industrial |sandwich |year[- ]long )?placements?(?: year)?", r"year in industry")
_GRADUATE = _rx(r"graduates?(?! degree)", r"grad", r"new grads?", r"new analysts?", r"trainee\w*", r"early careers?", r"absolvent\w*",
                r"berufseinsteiger\w*", r"einstiegsprogramm", r"jeunes? dipl[oô]m[ée]e?s?", r"neolaureat[oi]",
                r"reci[eé]n (?:graduad|titulad)[oa]s?", r"v\.?i\.?e\.?", r"apprentice(?:ship)?s?", r"ausbildung\w*",
                r"auszubildende\w*", r"azubi", r"alternan(?:ce|t|te)", r"apprendista", r"apprentissage")
_JUNIOR = _rx(r"juniora?", r"j[uú]nior", r"jr\.?", r"entry[- ]level", r"young professional", r"d[ée]butant\w*",
              r"associate product manager", r"(?:engineer|developer|analyst) (?:i|1)")
_EXPERIENCED = _rx(r"senior", r"s[eé]nior", r"sr\.?", r"lead", r"principal", r"staff", r"manager", r"director\w*",
                   r"head of", r"vp", r"vice president", r"associate director", r"leiter\w*", r"teamleiter\w*",
                   r"leitung", r"responsable", r"responsabile", r"direttore", r"jefe", r"kierownik", r"starszy",
                   r"chef de \w+", r"architect", r"experienced hires?")
# early-careers words in a recruiter/programme-owner title ("Graduate Recruitment Manager") are not the role
_RECRUITING = _rx(r"recruit\w*", r"talent acquisition", r"head of", r"program(?:me)? (?:manager|coordinator|lead)")
_YEARS = re.compile(r"(\d{1,2})\s*(?:\+|-\s*\d+)?\s*(?:years?|yrs|jahre\w*|ans|anni|años|lat)\b"
                    r"(?:\s*\+)?(?=\s*\)|\s*$|(?:\s+\S+){0,4}?\s+(?:experience|berufserfahrung|erfahrung|d'exp[ée]rience|esperienza|experiencia|do[sś]wiadczeni\w*))",
                    re.I)
# description: only phrases that describe THIS job ("previous internship experience" is not one)
_DESC = [
    ("working_student", _WORKING_STUDENT),
    ("intern", _rx(r"(?:this|our|the|your|during the|\d+[- ]months?) (?:internship|praktikum)", r"pflichtpraktikum",
                   r"praktikumsdauer", r"internship (?:duration|period|start)", r"contract: internship")),
    ("graduate", _rx(r"graduate (?:programme|program|scheme)", r"new grads?", r"trainee ?program\w*",
                     r"contract: (?:trainee|apprenticeship|international volunteer program)")),
    ("junior", _rx(r"entry[- ]level", r"berufseinsteiger\w*")),
]


def _years_level(text: str) -> str | None:
    m = _YEARS.search(text or "")
    return None if not m else ("experienced" if int(m.group(1)) >= 3 else "junior")


def seniority(title: str, description: str | None = None) -> str:
    t = title or ""
    if _WORKING_STUDENT.search(t):  # before experienced: "Senior Working Student" is a working student
        return "working_student"
    recruiting, senior = _RECRUITING.search(t), _EXPERIENCED.search(t)
    if recruiting and senior and not _JUNIOR.search(t):
        return "experienced"  # "Internship Program Manager", "Senior Manager, Graduate Recruitment"
    if _INTERN.search(t):
        return "intern"
    if not recruiting:
        if _PLACEMENT.search(t):
            return "placement"
        if _GRADUATE.search(t):
            return "graduate"
    if _JUNIOR.search(t):
        return "junior"
    if senior:
        return "experienced"
    if level := _years_level(t):
        return level
    d = description or ""
    if level := _years_level(d):
        return level
    return next((level for level, rx in _DESC if rx.search(d)), "unknown")


# --- role family ---------------------------------------------------------------------------
_FAMILIES = [  # order matters: first hit wins
    ("quant", _rx(r"quant\w*", r"strats?", r"trad(?:er|ers|ing)", r"algorithmic", r"market mak\w+", r"strategist")),
    ("product", _rx(r"product (?:manager|owner|management|designer)", r"produktmanager\w*", r"chef de produit",
                    r"ux", r"ui/ux", r"user experience")),
    ("security", _rx(r"security", r"cyber\w*", r"ciber\w*", r"penetration", r"pentest\w*", r"soc", r"infosec", r"cryptograph\w*",
                     r"sicherheit\w*", r"s[ée]curit[ée]", r"sicurezza", r"seguridad", r"red team", r"threat")),
    ("data_ml", _rx(r"data", r"machine learning", r"ml", r"ai", r"k[uü]nstliche intelligenz", r"deep learning", r"nlp",
                    r"llm\w*", r"computer vision", r"analytics", r"mlops", r"daten\w*", r"donn[ée]es", r"dati",
                    r"datos", r"intelligence artificielle", r"ia", r"generative", r"g[ée]n[ée]rative", r"statistic\w*")),
    # control theory / automation / robotics / GNC: before hardware and software ("Robotics Software Engineer")
    ("controls_robotics", _rx(r"control engineer\w*", r"controls?(?: systems?)? engineer\w*", r"control systems?",
                              r"controls engineering", r"automatic control", r"control theory", r"motion control",
                              r"flight control\w*", r"guidance", r"gnc", r"navigation and control", r"mpc",
                              r"regelungstechni\w*", r"regelungs\w*", r"automatique", r"controlli automatici",
                              r"automazione", r"automatica", r"control autom[aá]tico", r"(?<!test )automation engineer\w*",
                              r"industrial automation", r"automatisierungstechni\w*", r"automatisierung\w*",
                              r"plc", r"scada", r"robotic\w*", r"robotik\w*", r"robotique", r"robotica", r"rob[oó]tica",
                              r"autonom\w*", r"motion planning", r"path planning")),
    ("hardware_embedded", _rx(r"embedded", r"eingebettet\w*", r"firmware", r"hardware", r"fpga", r"asic", r"vlsi",
                              r"electronic\w*", r"elektronik\w*", r"[ée]lectronique", r"electrical", r"elektrotechnik",
                              r"pcb", r"rf", r"chip", r"semiconductor", r"avionic\w*", r"mechatroni\w*", r"silicon",
                              r"verification\w*", r"systemes embarqu[ée]s", r"embarqu[ée]", r"antenna\w*", r"microwave", r"optical",
                              r"ic design", r"detector\w*", r"hochfrequenz\w*", r"nachrichtentechnik", r"elektro\w*",
                              r"system ip", r"power engineer\w*", r"inbyggda")),
    ("software", _rx(r"software\w*", r"developer", r"entwickler\w*", r"softwareentwickl\w*", r"d[ée]veloppeu[rs]\w*",
                     r"sviluppatore", r"desarrollador\w*", r"mjukvar\w*", r"utvecklare", r"programist\w*", r"ontwikkelaar", r"programmer",
                     r"backend", r"back-end", r"frontend", r"front-end", r"full[- ]?stack", r"ios", r"android",
                     r"mobile", r"web", r"java\w*", r"python", r"c\+\+", r"golang", r"rust", r"kotlin",
                     r"\w*informati(?:[ck]\w*|que)", r"informationstechni\w*", r"computer science", r"test automation", r"qa",
                     r"sw", r"programming", r"programmier\w*", r"compiler\w*", r"gpu", r"logiciel\w*",
                     r"tech", r"technology", r"technologies")),
    ("it_infra", _rx(r"devops", r"sre", r"site reliability", r"infrastructure", r"infrastruktur", r"cloud",
                     r"network\w*", r"netzwerk\w*", r"r[ée]seaux?", r"system administrator", r"sysadmin",
                     r"administrat\w*", r"it support", r"it[- ]\w+", r"platform engineer\w*", r"linux", r"kubernetes",
                     r"database administrator", r"dba", r"helpdesk", r"service desk", r"technical support",
                     r"syst[eè]mes d.information", r"information systems?")),
    ("research", _rx(r"research\w*", r"forsch\w*", r"recherche", r"ricerca", r"investigaci[oó]n", r"phd",
                     r"doktorand\w*", r"postdoc\w*", r"scientist", r"r&d")),
    ("finance_business", _rx(r"financ\w*", r"finanz\w*", r"accounting", r"accountant", r"buchhalt\w*", r"controlling",
                             r"controller", r"audit\w*", r"tax", r"steuer\w*", r"sales", r"vertrieb\w*", r"marketing",
                             r"business", r"consult\w*", r"berater\w*", r"investment", r"banking", r"m&a", r"risk",
                             r"compliance", r"legal", r"recht\w*", r"hr", r"recruit\w*", r"talent acquisition", r"human resources", r"personal\w*",
                             r"operations", r"analyst", r"strategy", r"procurement", r"einkauf", r"treasury",
                             r"economist", r"wealth", r"asset management", r"equit(?:y|ies)", r"credit", r"kyc", r"aml")),
    # last: an engineering title that no family above claims (systems, mechanical, test, production, ...)
    ("engineering", _rx(r"\w*engineer\w*", r"\w*ing[ée]nieur\w*", r"\w*ingenieur\w*", r"technici\w*", r"\w*technik",
                        r"mechani\w*", r"aerospace", r"avionics", r"systems?",
                        r"syst[eè]mes?", r"systeme?", r"digital\w*")),
]


def role_family(title: str, department: str | None = None) -> str:
    """Title decides; the department only breaks a tie when the title says nothing."""
    for text in (title or "", department or ""):
        hit = next((fam for fam, rx in _FAMILIES if rx.search(text)), None)
        if hit:
            return hit
    return "other"


# --- everything for one posting ------------------------------------------------------------
_CLEARANCE_CODES = re.compile(r"(?<!\w)(?:SC|DV|eDV|NPPV\d?|Ü[23])(?!\w)")  # case-sensitive: "sc" is not SC
_CLEARANCE = _rx(r"security[- ]clear\w*", r"clearance", r"sicherheits[üu]berpr[üu]f\w*", r"habilitation",
                 r"secret d[ée]fense", r"nato secret", r"(?:sc|dv)[- ]clear\w*")


def _needs_clearance(text: str) -> bool:
    return bool(_CLEARANCE_CODES.search(text) or _CLEARANCE.search(text))


def _join(values) -> str | None:
    return ", ".join(dict.fromkeys(v for v in values if v)) or None


def classify(posting: JobPosting, entry: dict | None = None) -> dict:
    """The europe_tech columns for one posting. `entry` is its targets/europe_tech.json registry entry."""
    entry = entry or {}
    raw_locations = posting.locations or ([posting.location] if posting.location else [])
    geo = [locate(loc) for loc in raw_locations]
    remote = posting.remote if posting.remote is not None else any("remote" in (loc or "").lower() for loc in raw_locations)
    text = f"{posting.title or ''}\n{posting.description or ''}"
    return {
        "seniority": seniority(posting.title, posting.description),
        "role_family": role_family(posting.title, posting.department),
        "country": _join(iso for iso, _ in geo),
        "city": _join(city for _, city in geo),
        "remote": remote,
        "requires_clearance": bool(entry.get("clearance")) or _needs_clearance(text),
        "category": entry.get("category"),
        "tier": entry.get("tier"),
    }
