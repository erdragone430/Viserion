"""Europe scope: ISO-2 country codes and the names ATS facets / locations use for them.

europe_country(): country names/codes (discovery's Workday facets). locate(): one raw posting
location -> (ISO-2, city), adding ISO-code segments ("Budapest, HU") and a city map for
city-only locations ("London", "München").
"""
from __future__ import annotations

import re

# EU27 + UK, IE (in EU27), CH, NO, IS, LI, RS. Names: English + native/common ATS spellings.
EUROPE: dict[str, tuple[str, ...]] = {
    "AT": ("Austria", "Österreich"), "BE": ("Belgium", "België", "Belgique"), "BG": ("Bulgaria",),
    "HR": ("Croatia", "Hrvatska"), "CY": ("Cyprus",), "CZ": ("Czech Republic", "Czechia", "Česko"),
    "DK": ("Denmark", "Danmark"), "EE": ("Estonia", "Eesti"), "FI": ("Finland", "Suomi"),
    "FR": ("France",), "DE": ("Germany", "Deutschland"), "GR": ("Greece",), "HU": ("Hungary", "Magyarország"),
    "IE": ("Ireland",), "IT": ("Italy", "Italia"), "LV": ("Latvia",), "LT": ("Lithuania",),
    "LU": ("Luxembourg",), "MT": ("Malta",), "NL": ("Netherlands", "The Netherlands", "Nederland", "Holland"),
    "PL": ("Poland", "Polska"), "PT": ("Portugal",), "RO": ("Romania", "România"), "SK": ("Slovakia", "Slovak Republic"),
    "SI": ("Slovenia",), "ES": ("Spain", "España"), "SE": ("Sweden", "Sverige"),
    "GB": ("United Kingdom", "UK", "Great Britain", "England", "Scotland", "Wales", "Northern Ireland"),
    "CH": ("Switzerland", "Schweiz", "Suisse", "Svizzera"), "NO": ("Norway", "Norge"), "IS": ("Iceland",),
    "LI": ("Liechtenstein",), "RS": ("Serbia", "Srbija"),
}

_NAME_TO_ISO = {name.lower(): iso for iso, names in EUROPE.items() for name in names}
_NAME_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _NAME_TO_ISO), key=len, reverse=True)) + r")\b", re.I)


def europe_country(text: str | None) -> str | None:
    """ISO-2 if `text` names (or is) a European country, e.g. 'Germany' / 'United Kingdom' / 'DE'."""
    if not text:
        return None
    text = text.strip()
    if text.upper() in EUROPE:
        return text.upper()
    m = _NAME_RE.search(text)
    return _NAME_TO_ISO[m.group(1).lower()] if m else None


# major European tech/finance cities, for locations that name only the city
_CITY_NAMES = {  # "_" = space in a multi-word name
    "GB": "london manchester edinburgh glasgow cambridge oxford bristol belfast leeds birmingham reading",
    "IE": "dublin cork galway",
    "FR": "paris lyon toulouse marseille nice grenoble nantes lille bordeaux sophia_antipolis",
    "DE": "berlin munich münchen muenchen hamburg frankfurt cologne köln stuttgart düsseldorf dusseldorf karlsruhe "
          "dresden nuremberg nürnberg leipzig aachen bremen hannover ulm darmstadt mannheim heidelberg bonn",
    "NL": "amsterdam rotterdam eindhoven utrecht delft the_hague den_haag",
    "BE": "brussels bruxelles brussel antwerp antwerpen ghent gent leuven",
    "CH": "zurich zürich geneva genève basel lausanne bern zug",
    "AT": "vienna wien graz linz",
    "IT": "milan milano rome roma turin torino bologna florence firenze",
    "ES": "madrid barcelona valencia malaga málaga seville sevilla",
    "PT": "lisbon lisboa porto",
    "SE": "stockholm gothenburg göteborg malmö malmo",
    "DK": "copenhagen københavn aarhus",
    "NO": "oslo trondheim bergen",
    "FI": "helsinki espoo tampere",
    "PL": "warsaw warszawa kraków krakow cracow wrocław wroclaw gdańsk gdansk poznań poznan łódź lodz katowice",
    "CZ": "prague praha brno",
    "HU": "budapest", "RO": "bucharest bucurești cluj cluj-napoca iasi", "BG": "sofia", "GR": "athens",
    "HR": "zagreb", "RS": "belgrade", "SI": "ljubljana", "SK": "bratislava", "EE": "tallinn", "LV": "riga",
    "LT": "vilnius", "IS": "reykjavik", "MT": "valletta", "CY": "nicosia limassol",
}
CITIES: dict[str, str] = {name.replace("_", " "): iso for iso, names in _CITY_NAMES.items() for name in names.split()}

_NOT_EUROPE = re.compile(r"\b(united states|usa|u\.s\.|us|canada|ontario|australia|india|singapore|china|japan)\b", re.I)
# US state codes that are also European ISO-2 codes (AL Albania/Alabama, DE, MD, ME, MT, VA), and US
# places that commonly appear in postings with them. "Wilmington, DE" is Delaware, not Germany.
_US_STATE_CLASH = {
    "AL": "huntsville birmingham montgomery mobile",
    "DE": "wilmington newark dover middletown delaware",
    "MD": "baltimore bethesda columbia rockville annapolis gaithersburg germantown silver_spring fort_meade",
    "ME": "portland augusta bangor",
    "MT": "helena billings bozeman missoula",
    "VA": "richmond arlington reston mclean herndon alexandria norfolk chantilly fairfax falls_church virginia_beach",
}
_US_PLACES = {code: {n.replace("_", " ") for n in names.split()} for code, names in _US_STATE_CLASH.items()}

_NOT_CITY = re.compile(r"^(remote|hybrid|\d+ locations|multiple locations|europe|emea)$", re.I)


def _city_iso(seg: str) -> str | None:
    seg = seg.lower()
    return CITIES.get(seg) or CITIES.get(seg.split()[0])  # "Frankfurt am Main", "Paris La Défense"


def locate(text: str | None) -> tuple[str | None, str | None]:
    """(ISO-2, city) for one raw posting location, or (None, None) if it isn't recognisably European.

    A trailing 2-letter segment is read as a country code, except after a known US place for the
    state codes that clash with European ones (_US_STATE_CLASH: "Wilmington, DE", "Reston, VA").
    """
    segs = [s.strip() for s in re.split(r",|;|\s[-–|/]\s|[()]", text or "") if s.strip()]
    if not segs:
        return None, None
    iso = europe_country(text)
    if iso and _NOT_EUROPE.fullmatch(segs[-1]) and not any(s.lower() in _NAME_TO_ISO for s in segs):
        return None, None  # a country name inside a place name: "North Wales, United States"
    if not iso and len(segs[-1]) == 2 and segs[-1].upper() in EUROPE:
        code = segs[-1].upper()
        if len(segs) >= 2 and segs[-2].lower() in _US_PLACES.get(code, ()):
            return None, None  # "Wilmington, DE", "Reston, VA": a US state, not a European country
        iso = code
    if not iso:
        # city-only location; refuse when anything else hints at a non-European namesake ("Cambridge, MA")
        hit = next((_city_iso(s) for s in segs if _city_iso(s)), None)
        others = [s for s in segs if not _city_iso(s)]
        if hit and not any(len(s) == 2 and s.isupper() or _NOT_EUROPE.search(s) for s in others):
            iso = hit
    if not iso:
        return None, None
    city = next((s for s in segs if _city_iso(s)), None) or next(
        (s for s in segs if not _NOT_CITY.match(s) and not europe_country(s) and not (len(s) == 2 and s.upper() in EUROPE)), None)
    return iso, city
