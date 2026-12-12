"""France INSEE Sirene REST API adapter with cursor pagination."""
from __future__ import annotations

import os
from typing import Any

from .api_base import BaseApiSource
from .storage import Storage

BASE_URL = "https://api.insee.fr/api-sirene/3.11/siret"
AUTH_HEADER = "X-INSEE-Api-Key-Integration"
PAGE_SIZE = 1000
MIN_INTERVAL = 2.2


class InseeSireneSource(BaseApiSource):
    country = "France"

    def __init__(
        self,
        storage: Storage,
        *,
        naf_codes: list[str],
        only_active: bool = True,
        api_key: str | None = None,
        base_url: str = BASE_URL,
        auth_header: str = AUTH_HEADER,
        **kwargs: Any,
    ) -> None:
        kwargs.setdefault("min_interval", MIN_INTERVAL)
        super().__init__(storage, **kwargs)
        self.api_key = api_key or os.environ.get("INSEE_API_KEY", "")
        if not self.api_key:
            raise ValueError("INSEE_API_KEY is not set")
        self.naf_codes = naf_codes
        self.only_active = only_active
        self.base_url = base_url
        self.auth_header = auth_header
        self.source_organization = "INSEE Sirene"
        self.default_sector = ", ".join(f"NAF {c}" for c in naf_codes)

    @property
    def state_key(self) -> str:
        return f"{self.source_organization}|{','.join(sorted(self.naf_codes))}"

    @property
    def query(self) -> str:
        naf = " OR ".join(f"activitePrincipaleEtablissement:{c}" for c in self.naf_codes)
        clause = f"({naf})"
        if self.only_active:
            clause += " AND etatAdministratifEtablissement:A"
        return f"periode({clause})"

    def fetch_batch(self, cursor: str | None) -> tuple[list[dict[str, Any]], str | None]:
        params = {"q": self.query, "nombre": PAGE_SIZE, "curseur": cursor or "*"}
        data = self.get_json(
            self.base_url,
            params=params,
            headers={self.auth_header: self.api_key, "Accept": "application/json"},
        )
        items = data.get("etablissements", [])
        header = data.get("header", {})
        current, nxt = header.get("curseur"), header.get("curseurSuivant")
        return items, (nxt if items and nxt and nxt != current else None)

    def to_raw(self, item: dict[str, Any]) -> dict[str, str]:
        legal = item.get("uniteLegale") or {}
        addr = item.get("adresseEtablissement") or {}
        name = legal.get("denominationUniteLegale") or " ".join(
            filter(None, (legal.get("prenomUsuelUniteLegale"), legal.get("nomUniteLegale")))
        )
        periods = item.get("periodesEtablissement") or [{}]
        naf = periods[0].get("activitePrincipaleEtablissement", "")
        return {
            "company_name": name,
            "city": addr.get("libelleCommuneEtablissement", ""),
            "industry_sector": f"NAF {naf}" if naf else "",
        }
