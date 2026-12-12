"""Norway: Enhetsregisteret open API (keyless, NLOD).

Uses stratified random page sampling across the alphabetical result set while filtering
bankruptcy estates (KBO), sole proprietors (ENK), and zero-employee shell companies.
"""
from __future__ import annotations

import math
import os
import random
import time
from typing import Iterator, Optional

import httpx

from registry_kit.schema import Candidate

API = "https://data.brreg.no/enhetsregisteret/api/enheter"
SOURCE_NAME = "Enhetsregisteret (Brønnøysundregistrene)"
PROVENANCE = "Brønnøysundregistrene (NLOD)"
USER_AGENT = os.environ.get("REGISTRY_KIT_USER_AGENT", "RegistryCollectorKit/0.1")
MIN_INTERVAL_S = 1.0
MAX_PAGE_SIZE = 100
MAX_PAGES = 8
PAGE_LIMIT = 100
MIN_PAGES = 3
SHELL_WORDS = ("HOLDING", "INVEST", "EIENDOM")
_BANKRUPTCY_ESTATE = "KBO"
_SOLE_PROPRIETOR = "ENK"


def search_params(naeringskode: str, page: int, size: int = MAX_PAGE_SIZE) -> dict:
    return {
        "naeringskode": naeringskode,
        "konkurs": "false",
        "underAvvikling": "false",
        "page": page,
        "size": min(size, MAX_PAGE_SIZE),
    }


def _text(value) -> Optional[str]:
    return value.strip() or None if isinstance(value, str) else None


def _address(addr: Optional[dict]) -> Optional[str]:
    if not addr:
        return None
    town = " ".join(p for p in (addr.get("postnummer"), addr.get("poststed")) if p)
    parts = [p.strip() for p in [*(addr.get("adresse") or []), town] if p and p.strip()]
    return ", ".join(parts) or None


def is_shell(name: str, employees) -> bool:
    return not employees and any(w in name.upper() for w in SHELL_WORDS)


def spread_pages(total_pages: int, want: int, seed=0) -> list[int]:
    """Return ``want`` distinct page indices drawn from equal stripes of ``total_pages``."""
    total_pages = min(total_pages, PAGE_LIMIT)
    if total_pages <= 0 or want <= 0:
        return []
    if want >= total_pages:
        return list(range(total_pages))
    rng = random.Random(seed)
    return [rng.randrange(i * total_pages // want, (i + 1) * total_pages // want) for i in range(want)]


def parse_unit(raw: dict) -> Optional[Candidate]:
    if raw.get("konkurs") or raw.get("underAvvikling") or raw.get("underTvangsavviklingEllerTvangsopplosning"):
        return None
    if raw.get("slettedato"):
        return None
    name, orgnr = _text(raw.get("navn")), _text(raw.get("organisasjonsnummer"))
    if not name or not orgnr or "KONKURSBO" in name.upper():
        return None
    if (raw.get("organisasjonsform") or {}).get("kode") in (_BANKRUPTCY_ESTATE, _SOLE_PROPRIETOR):
        return None
    if is_shell(name, raw.get("antallAnsatte")):
        return None
    return Candidate(
        name=name,
        country="NO",
        legal_id=orgnr,
        activity_code=(raw.get("naeringskode1") or {}).get("kode"),
        address=_address(raw.get("forretningsadresse")),
        website=_text(raw.get("hjemmeside")),
        source_name=SOURCE_NAME,
        source_url=f"{API}/{orgnr}",
        phone=_text(raw.get("telefon")),
        email=_text(raw.get("epostadresse")),
        provenance=PROVENANCE,
        mobile=_text(raw.get("mobil")),
    )


def fetch_candidates(
    naeringskode: str,
    limit: int,
    client: Optional[httpx.Client] = None,
    exclude=frozenset(),
) -> Iterator[Candidate]:
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20)

    def get(params: dict) -> dict:
        resp = client.get(API, params=params)
        resp.raise_for_status()
        time.sleep(MIN_INTERVAL_S)
        return resp.json()

    try:
        probe = get(search_params(naeringskode, 0, size=1))
        total = (probe.get("page") or {}).get("totalElements", 0)
        total_pages = min(math.ceil(total / MAX_PAGE_SIZE), PAGE_LIMIT)
        if not total_pages or limit <= 0:
            return
        rng = random.Random(naeringskode)
        k = min(total_pages, MAX_PAGES, max(MIN_PAGES, math.ceil(limit / 4)))
        order = spread_pages(total_pages, k, seed=naeringskode)
        rest = [p for p in range(total_pages) if p not in order]
        rng.shuffle(rest)
        take, yielded = math.ceil(limit / k), 0
        for page in (order + rest)[:MAX_PAGES]:
            units = get(search_params(naeringskode, page)).get("_embedded", {}).get("enheter", [])
            ok = [
                c for c in map(parse_unit, units)
                if c and c.activity_code == naeringskode and c.legal_id not in exclude
            ]
            for c in rng.sample(ok, min(take, len(ok))):
                yield c
                yielded += 1
                if yielded >= limit:
                    return
    finally:
        if own:
            client.close()
