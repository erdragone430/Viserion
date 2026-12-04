"""Builds the europe_tech scrapers from the registry (targets/europe_tech.json, gitignored).

Only entries with status "verified" and an ats that has an adapter in scrapers.ats.ADAPTERS
become scrapers; the rest are logged and skipped. The registry's "host_limits" are applied to the
HTTP client's per-host gate. A missing file means the feed is a no-op.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from scrapers.ats import ADAPTERS, AtsAdapter
from scrapers.http import set_host_limits

logger = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parent / "europe_tech.json"


def load_scrapers(path: str | os.PathLike | None = None) -> list[AtsAdapter]:
    path = Path(path or os.environ.get("EUROPE_REGISTRY_PATH") or DEFAULT_PATH)
    if not path.exists():
        logger.info("europe_tech: no registry at %s, feed has no scrapers", path)
        return []
    registry = json.loads(path.read_text())
    set_host_limits(registry.get("host_limits") or {})
    scrapers, skipped = [], 0
    for entry in registry.get("companies", []):
        cls = ADAPTERS.get(entry.get("ats"))
        if entry.get("status") != "verified" or cls is None:
            skipped += 1
            logger.debug("europe_tech: skipping %s (status=%s, ats=%s)", entry.get("slug"), entry.get("status"), entry.get("ats"))
            continue
        scraper = cls(entry["slug"], **(entry.get("ids") or {}))
        scraper.entry = entry  # category/tier/clearance for the classifier
        scrapers.append(scraper)
    logger.info("europe_tech: %d scrapers from %s, %d entries skipped (not verified or no adapter)",
                len(scrapers), path, skipped)
    return scrapers
