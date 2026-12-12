"""US Connecticut Business Registry open SODA API adapter (Public Domain)."""
from __future__ import annotations

import math
import os
import random
import re
import time
from typing import Iterator, Optional

import httpx

from registry_kit.schema import Candidate

DOMAIN = "data.ct.gov"
RESOURCE = f"https://{DOMAIN}/resource/n7gp-d28j.json"
SOURCE_NAME = "Connecticut Business Registry (data.ct.gov)"
PROVENANCE = "Connecticut Secretary of the State (Public Domain)"
USER_AGENT = os.environ.get("REGISTRY_KIT_USER_AGENT", "RegistryCollectorKit/0.1")
MIN_INTERVAL_S = 1.0
MAX_CHUNKS = 4
CHUNK_MIN = 25

COMPANY_TYPES = frozenset({
    "LLC", "Stock", "Limited Partnership", "LLP", "B Corp", "General Partnerships", "Stock Specially Chartered"
})
_NAICS = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_SUFFIX = re.compile(
    r"[\s,]+(L\.?L\.?C\.?|L\.?L\.?P\.?|P\.?L\.?L\.?C\.?|INC\.?|INCORPORATED|CORP\.?|CORPORATION|"
    r"CO\.?|COMPANY|LTD\.?|LIMITED|L\.?P\.?|P\.?C\.?)$",
    re.I,
)
_BUSINESS_WORDS = frozenset("""
and associates bros brothers builder builders building buildings cabinet cabinets carpentry ceramic coating coatings
company concrete construction contracting contractor contractors custom decor decorating design designs development
distribution distributors door doors drywall electric energy enterprise enterprises exterior exteriors fabrication
fence flooring floor floors general glass glazing group hardware home homes improvement improvements industrial
industries installation installations insulation interior interiors lumber machine maintenance manufacturing masonry
materials metal metals millwork painting paint paints partners paving plastering plumbing pro products professional
properties property remodeling renovation renovations repair repairs restoration roof roofing services service siding
solutions sons stone supply supplies systems tile trading trade wholesale window windows wood works
""".split())


def naics6(text) -> Optional[str]:
    m = _NAICS.search(text) if isinstance(text, str) else None
    return m.group(1) if m else None


def _text(value) -> Optional[str]:
    return value.strip() or None if isinstance(value, str) else None


def looks_like_individual(name: str) -> bool:
    """Filter out single-member personal-name entities lacking commercial tokens."""
    core = name.strip()
    while True:
        stripped = _SUFFIX.sub("", core)
        if stripped == core:
            break
        core = stripped
    if "&" in core or any(ch.isdigit() for ch in core):
        return False
    tokens = [t for t in re.split(r"[\s,]+", core) if t]
    if not 2 <= len(tokens) <= 3 or not all(re.fullmatch(r"[A-Za-z][A-Za-z.'\-]*", t) for t in tokens):
        return False
    return not any(t.lower().strip(".") in _BUSINESS_WORDS for t in tokens)


def _address(raw: dict) -> Optional[str]:
    street = ", ".join(p for p in (_text(raw.get("billingstreet")), _text(raw.get("billing_unit"))) if p)
    state_zip = " ".join(p for p in (_text(raw.get("billingstate")), _text(raw.get("billingpostalcode"))) if p)
    country = _text(raw.get("billingcountry"))
    if country and country.upper() in ("US", "USA", "UNITED STATES"):
        country = None
    parts = [p for p in (street, _text(raw.get("billingcity")), state_zip, country) if p]
    return ", ".join(parts) or None


def parse_row(raw: dict) -> Optional[Candidate]:
    if raw.get("status") != "Active" or raw.get("business_type") not in COMPANY_TYPES:
        return None
    name, acct, code = _text(raw.get("name")), _text(raw.get("accountnumber")), naics6(raw.get("naics_code"))
    if not name or not acct or not code or looks_like_individual(name):
        return None
    return Candidate(
        name=name,
        country="US",
        legal_id=acct,
        activity_code=code,
        address=_address(raw),
        website=None,
        source_name=SOURCE_NAME,
        source_url=f"{RESOURCE}?accountnumber={acct}",
        phone=None,
        email=_text(raw.get("business_email_address")),
        provenance=PROVENANCE,
    )


def search_params(naics: str, offset: int, limit: int) -> dict:
    return {"$where": f"status='Active' AND naics_code like '%{naics}%'", "$order": "accountnumber", "$offset": offset, "$limit": limit}


def fetch_candidates(
    naics: str,
    limit: int,
    client: Optional[httpx.Client] = None,
    exclude=frozenset(),
) -> Iterator[Candidate]:
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30)

    def get(params: dict):
        resp = client.get(RESOURCE, params=params)
        resp.raise_for_status()
        time.sleep(MIN_INTERVAL_S)
        return resp.json()

    try:
        total = int(get({"$select": "count(*)", "$where": f"status='Active' AND naics_code like '%{naics}%'"})[0]["count"])
        if total == 0 or limit <= 0:
            return
        chunk = max(CHUNK_MIN, math.ceil(3 * limit / MAX_CHUNKS))
        rng = random.Random(naics)
        if total <= chunk * MAX_CHUNKS:
            starts, chunk = [0], total
        else:
            span = total - chunk
            starts = [
                rng.randrange(i * span // MAX_CHUNKS, max((i + 1) * span // MAX_CHUNKS, i * span // MAX_CHUNKS + 1))
                for i in range(MAX_CHUNKS)
            ]
        pool = []
        for start in starts:
            for raw in get(search_params(naics, start, chunk)):
                c = parse_row(raw)
                if c and c.activity_code == naics and c.legal_id not in exclude:
                    pool.append(c)
        seen = set()
        rng.shuffle(pool)
        for c in pool:
            if c.legal_id not in seen:
                seen.add(c.legal_id)
                yield c
                if len(seen) >= limit:
                    return
    finally:
        if own:
            client.close()
