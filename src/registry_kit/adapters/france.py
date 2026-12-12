"""France: Recherche d'entreprises open API (keyless, Licence Ouverte 2.0)."""
from __future__ import annotations

import os
import time
from typing import Iterator, Optional

import httpx

from registry_kit.schema import Candidate

API = "https://recherche-entreprises.api.gouv.fr/search"
SOURCE_NAME = "Recherche d'entreprises (data.gouv.fr)"
USER_AGENT = os.environ.get("REGISTRY_KIT_USER_AGENT", "RegistryCollectorKit/0.1")
MIN_INTERVAL_S = 0.5


def search_params(naf_code: str, page: int, per_page: int = 25) -> dict:
    return {"activite_principale": naf_code, "etat_administratif": "A", "page": page, "per_page": per_page}


def parse_company(raw: dict) -> Optional[Candidate]:
    if raw.get("etat_administratif") != "A" or raw.get("statut_diffusion") != "O":
        return None
    name = (raw.get("nom_complet") or "").strip()
    if not name:
        return None
    siege = raw.get("siege") or {}
    return Candidate(
        name=name,
        country="FR",
        legal_id=raw["siren"],
        activity_code=raw.get("activite_principale"),
        address=siege.get("adresse") or None,
        website=siege.get("site_internet") or None,
        source_name=SOURCE_NAME,
        source_url=f"https://annuaire-entreprises.data.gouv.fr/entreprise/{raw['siren']}",
    )


def fetch_candidates(naf_code: str, limit: int, client: Optional[httpx.Client] = None) -> Iterator[Candidate]:
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20)
    try:
        page, yielded = 1, 0
        while yielded < limit:
            resp = client.get(API, params=search_params(naf_code, page))
            resp.raise_for_status()
            results = resp.json().get("results", [])
            if not results:
                return
            for raw in results:
                candidate = parse_company(raw)
                if candidate:
                    yield candidate
                    yielded += 1
                    if yielded >= limit:
                        return
            page += 1
            time.sleep(MIN_INTERVAL_S)
    finally:
        if own:
            client.close()
