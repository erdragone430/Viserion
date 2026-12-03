"""Europe scope: ISO-2 country codes and the names ATS facets / locations use for them.

ponytail: discovery only needs country-name matching for Workday facets today; the
Phase 5 location classifier extends this module (city map, ambiguity rules).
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
