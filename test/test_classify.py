"""ponytail check: run with `python -m test.test_classify` from the repo root (no network)."""
from __future__ import annotations

from scrapers.base import JobPosting
from scrapers.classify import classify, role_family, seniority
from scrapers.geo import europe_country, locate

# (title, description, seniority, role_family)
CASES = [
    # contract type stated by the adapter (Société Générale) when the title says nothing
    ("Data Scientist – DataLab Inspection et Audit", "Contract: Internship\nVous rejoindrez l'équipe.", "intern", "data_ml"),
    ("V.I.E. Sales Analyst", "Contract: International Volunteer Program\n", "graduate", "finance_business"),
    ("Analyste ESG", "Contract: Permanent contract\n", "unknown", "other"),
    # T27: tech roles that used to land in other / finance_business
    ("Working Student GPU programming", None, "working_student", "software"),
    ("Junior SW Engineer", None, "junior", "software"),
    ("GPU Compiler Intern", None, "intern", "software"),
    ("EMEA Global Technology – Global Markets Technology – Technology 2027 Apprentice – Bromley", None, "graduate", "software"),
    ("Tech Internship Program (They/She/He)", None, "intern", "software"),
    ("STAGE 2027 - Développement logiciel : ingénieur en simulation de systèmes (h/f)", None, "intern", "software"),
    ("Duales Studium: \"Elektro- und Informationstechnik - Nachrichtentechnik\" (w/m/d), Ulm, Start 2027", None,
     "working_student", "hardware_embedded"),
    ("STAGE 2027 - Ingénieur en digitalisation et IA en production (ALL GENDER)", None, "intern", "data_ml"),
    ("Stage IA Générative", None, "intern", "data_ml"),
    ("Industrial Placement Antenna Engineer", None, "placement", "hardware_embedded"),
    ("Verification Intern - Solutions Engineering", None, "intern", "hardware_embedded"),
    ("Graduate Detector IC Design Engineer", None, "graduate", "hardware_embedded"),
    ("Werkstudent (w/m/d) - Technical Support", None, "working_student", "it_infra"),
    ("2027 Summer Analyst - Strats", None, "intern", "quant"),
    ("Graduate Systems Engineer", None, "graduate", "engineering"),
    # controls / robotics / GNC are their own (notified) family; mechanical/systems stay "engineering" (stored)
    ("Praktikum Regelungstechnik (m/w/d)", None, "intern", "controls_robotics"),
    ("Werkstudent Regelungs- und Automatisierungstechnik", None, "working_student", "controls_robotics"),
    ("Control Systems Engineer - Graduate Programme 2027", None, "graduate", "controls_robotics"),
    ("GNC Engineer Intern", None, "intern", "controls_robotics"),
    ("Stage - Ingénieur Automatique et Commande (H/F)", None, "intern", "controls_robotics"),
    ("Tirocinio Controlli Automatici", None, "intern", "controls_robotics"),
    ("Robotics Software Engineer Intern", None, "intern", "controls_robotics"),
    ("Internship Autonomous Systems", None, "intern", "controls_robotics"),
    ("Flight Controls Engineer Placement", None, "placement", "controls_robotics"),
    ("Test Automation Engineer Intern", None, "intern", "software"),
    ("Mechanical Design Engineer Intern", None, "intern", "engineering"),
    ("#Discover I 2027-2028 MANUFACTURING ENGINEERING S19 Internship", None, "intern", "engineering"),
    ("Stress Engineer Intern (f/m)", None, "intern", "engineering"),
    ("STAGE 2027 - Ingénieur Production (ALL GENDER)", None, "intern", "engineering"),
    ("Praktikum in der Entwicklung von Space Mechanismen (d/m/w)", None, "intern", "engineering"),
    ("Werkstudent Systems-Engineering (w/m/d)", None, "working_student", "engineering"),
    # still not tech
    ("Praktikum Compliance Systems and Processes", None, "intern", "finance_business"),
    ("Stage Conseiller Clientèle Particuliers", None, "intern", "other"),
    ("Finance Intern – CFO Office", None, "intern", "finance_business"),
    # English
    ("Software Engineering Intern (Summer 2027)", None, "intern", "software"),
    ("Quantitative Research Internship - London", None, "intern", "quant"),
    ("Summer Analyst 2027 - Global Markets", None, "intern", "finance_business"),
    ("Summer Associate - Investment Banking", None, "intern", "finance_business"),
    ("Off-Cycle Internship, Equities Technology", None, "intern", "software"),
    ("2027 | EMEA | London | FICC & Equities (Sales & Trading) | Seasonal/OffCycle", None, "intern", "quant"),
    ("2027 | EMEA | Frankfurt | Engineering | New Analyst", None, "graduate", "finance_business"),
    ("Spring Week 2027 - Technology", None, "intern", "software"),
    ("Industrial Placement - Embedded Software", None, "placement", "hardware_embedded"),
    ("Year in Industry: Data Science", None, "placement", "data_ml"),
    ("Software Engineer Placement Year 2027/28", None, "placement", "software"),
    ("Graduate Software Engineer", None, "graduate", "software"),
    ("Graduate Programme - Cyber Security", None, "graduate", "security"),
    ("New Grad Software Engineer, Backend", None, "graduate", "software"),
    ("Early Careers: Hardware Engineer", None, "graduate", "hardware_embedded"),
    ("Technology Apprenticeship (Level 6)", None, "graduate", "software"),
    ("Junior Quantitative Developer", None, "junior", "quant"),
    ("Jr. Data Engineer", None, "junior", "data_ml"),
    ("Entry-Level FPGA Engineer", None, "junior", "hardware_embedded"),
    ("Software Engineer I", None, "junior", "software"),
    ("Associate Product Manager", None, "junior", "product"),
    ("Senior Software Engineer", None, "experienced", "software"),
    ("Sr. Site Reliability Engineer", None, "experienced", "it_infra"),
    ("Staff Machine Learning Engineer", None, "experienced", "data_ml"),
    ("Principal Security Architect", None, "experienced", "security"),
    ("Engineering Manager, Platform", None, "experienced", "engineering"),
    ("Quantitative Developer | Experienced Hire", None, "experienced", "quant"),
    ("Head of Research", None, "experienced", "research"),
    ("VP, Equity Derivatives Trading", None, "experienced", "quant"),
    ("Associate Director, Risk", None, "experienced", "finance_business"),
    ("Lead DevOps Engineer", None, "experienced", "it_infra"),
    ("Software Engineer (5+ years)", None, "experienced", "software"),
    ("Backend Developer", "You bring 5+ years of professional experience with Go.", "experienced", "software"),
    ("Backend Developer", "1-2 years of experience with Python.", "junior", "software"),
    ("Software Engineer", "Join our graduate programme starting September 2027.", "graduate", "software"),
    ("Product Owner", None, "unknown", "product"),
    ("Research Scientist", None, "unknown", "research"),
    # false positives
    ("Associate - Fixed Income Sales", None, "unknown", "finance_business"),
    ("Associate, Software Engineering", None, "unknown", "software"),
    ("Data Scientist", "A graduate degree required in a quantitative field.", "unknown", "data_ml"),
    ("Backend Engineer", "Previous internship experience is a plus.", "unknown", "software"),
    ("Senior Working Student Data Analytics", None, "working_student", "data_ml"),
    ("Senior Manager, Graduate Recruitment", None, "experienced", "finance_business"),
    ("Internship Program Manager", None, "experienced", "other"),
    ("Talent Acquisition Intern", None, "intern", "finance_business"),
    ("Early Stage Venture Analyst", None, "unknown", "finance_business"),
    # German
    ("Praktikum Softwareentwicklung (m/w/d)", None, "intern", "software"),
    ("Praktikant (w/m/d) Embedded Systems", None, "intern", "hardware_embedded"),
    ("Werkstudent (m/w/d) Data Engineering", None, "working_student", "data_ml"),
    ("Werkstudentin IT-Sicherheit", None, "working_student", "security"),
    ("Masterarbeit: Radar Signal Processing", None, "intern", "other"),
    ("Duales Studium Informatik 2027", None, "working_student", "software"),
    ("Ausbildung Fachinformatiker Systemintegration", None, "graduate", "software"),
    ("Trainee Programm IT (m/w/d)", None, "graduate", "other"),
    ("Absolvent / Berufseinsteiger Softwareentwicklung", None, "graduate", "software"),
    ("Teamleiter Softwareentwicklung", None, "experienced", "software"),
    ("Softwareentwickler C++ (m/w/d)", "Mindestens 5 Jahre Berufserfahrung", "experienced", "software"),
    # French
    ("Stage - Ingénieur logiciel embarqué H/F", None, "intern", "hardware_embedded"),
    ("Stagiaire Data Scientist", None, "intern", "data_ml"),
    ("Alternance - Développeur Full Stack", None, "graduate", "software"),
    ("VIE - Analyste Cybersécurité", None, "graduate", "security"),
    ("Jeune diplômé - Ingénieur Réseaux", None, "graduate", "it_infra"),
    ("Chef de projet informatique", None, "experienced", "software"),
    # Italian
    ("Stage Sviluppatore Software", None, "intern", "software"),
    ("Tirocinio Data Analyst", None, "intern", "data_ml"),
    ("Neolaureati - Programma Graduate", None, "graduate", "other"),
    # Spanish
    ("Prácticas Desarrollador Backend", None, "intern", "software"),
    ("Becario/a Ciberseguridad", None, "intern", "security"),
    ("Desarrollador Junior Java", None, "junior", "software"),
    # Dutch
    ("Stagiair Software Development", None, "intern", "software"),
    ("Afstudeerstage Machine Learning", None, "intern", "data_ml"),
    # Polish
    ("Staż - Programista Python", None, "intern", "software"),
    ("Praktykant / Praktykantka IT Support", None, "intern", "it_infra"),
    ("Starszy Programista Java", None, "experienced", "software"),
    # T32 (Saab): Swedish / Finnish early-career words
    ("Examensarbete 30hp inom analys av produktionsdata", None, "intern", "other"),
    ("Summer job 2027 for university/college and high school students", None, "intern", "other"),
    ("LIA-praktik Arboga", None, "intern", "other"),
    ("Juniora mjukvaruutvecklare inom inbyggda system", None, "junior", "hardware_embedded"),
    ("Harjoittelija, ohjelmistokehitys", None, "intern", "other"),
]

# geo.locate: one raw location -> (ISO-2, city); the Europe filter every non-prefiltered adapter relies on
LOCATIONS = [
    ("Budapest, HU", ("HU", "Budapest")), ("Rotterdam, NL", ("NL", "Rotterdam")),
    ("London", ("GB", "London")), ("München", ("DE", "München")),
    ("Frankfurt am Main", ("DE", "Frankfurt am Main")), ("Paris La Défense", ("FR", "Paris La Défense")),
    ("Cambridge, United Kingdom", ("GB", "Cambridge")), ("Cambridge, MA", (None, None)),
    ("Zürich, Switzerland", ("CH", "Zürich")), ("Warsaw, Masovian Voivodeship, Poland", ("PL", "Warsaw")),
    ("Dublin, Ireland | Remote", ("IE", "Dublin")), ("Remote - Germany", ("DE", None)),
    ("North Wales, United States", (None, None)), ("Toronto, Ontario, Canada", (None, None)),
    ("New York, NY", (None, None)), ("Singapore", (None, None)),
    ("Multiple locations", (None, None)), ("Remote", (None, None)), ("", (None, None)),
    # US state codes that are also European ISO codes
    ("Wilmington, DE", (None, None)), ("Newark, DE", (None, None)), ("Reston, VA", (None, None)),
    ("Baltimore, MD", (None, None)), ("Helena, MT", (None, None)), ("Huntsville, AL", (None, None)),
    ("Munich, DE", ("DE", "Munich")), ("Erlangen, DE", ("DE", "Erlangen")), ("Milan, IT", ("IT", "Milan")),
    ("Birmingham, United Kingdom", ("GB", "Birmingham")),
]


def demo() -> None:
    bad = [(t, (s, f), (seniority(t, d), role_family(t))) for t, d, s, f in CASES
           if (seniority(t, d), role_family(t)) != (s, f)]
    assert not bad, "\n".join(map(str, bad))
    assert len(CASES) >= 60
    bad = [(t, want, locate(t)) for t, want in LOCATIONS if locate(t) != want]
    assert not bad, "\n".join(map(str, bad))
    assert [europe_country(t) for t in ("Germany", "de", "Österreich", "The Netherlands", "United States", None)] == \
        ["DE", "DE", "AT", "NL", None, None]

    p = JobPosting("acme", "1", "Graduate Software Engineer", None, None,
                   locations=["London, United Kingdom", "München, Germany", "Remote - Germany", "New York, NY"])
    c = classify(p, {"category": "defense", "tier": 1, "clearance": False})
    assert c["country"] == "GB, DE" and c["city"] == "London, München", c
    assert c["remote"] is True and c["requires_clearance"] is False and (c["category"], c["tier"]) == ("defense", 1)
    assert c["seniority"] == "graduate" and c["role_family"] == "software"

    # adapter value beats location text; single `location` used when `locations` is empty
    p = JobPosting("acme", "2", "Intern", "Remote, Paris, France", None, remote=False)
    assert classify(p)["remote"] is False and classify(p)["country"] == "FR"
    assert classify(JobPosting("acme", "3", "Intern", None, None))["country"] is None
    # a European country name inside a non-European place name is not Europe
    p = JobPosting("acme", "4", "Banker", None, None, locations=["North Wales, United States", "New England, US"])
    assert classify(p)["country"] is None
    p = JobPosting("acme", "5", "Intern", "London, United Kingdom / New York, United States", None)
    assert classify(p)["country"] == "GB"

    clear = lambda title, desc=None, entry=None: classify(JobPosting("a", "x", title, None, None, description=desc), entry)[
        "requires_clearance"]
    assert clear("Graduate Engineer", None, {"clearance": True})
    assert clear("Graduate Systems Engineer (SC Clearance)")
    assert clear("Intern", "Candidates must be eligible for DV clearance.")
    assert clear("Praktikum", "Bereitschaft zur Sicherheitsüberprüfung (Ü2)")
    assert clear("Stage", "Poste soumis à habilitation secret défense")
    assert not clear("Intern - Disc Operations", "We use scikit-learn and sc tools.")
    print("ok")


if __name__ == "__main__":
    demo()
