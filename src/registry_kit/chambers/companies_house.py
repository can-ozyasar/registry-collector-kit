"""UK Companies House advanced company search REST API adapter."""
from __future__ import annotations

import os
from typing import Any

from .api_base import BaseApiSource
from .storage import Storage

BASE_URL = "https://api.company-information.service.gov.uk/advanced-search/companies"
PAGE_SIZE = 500
MIN_INTERVAL = 0.6


class CompaniesHouseSource(BaseApiSource):
    country = "United Kingdom"

    def __init__(
        self,
        storage: Storage,
        *,
        sic_codes: list[str],
        location: str | None = None,
        status: str = "active",
        incorporated_from: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> None:
        kwargs.setdefault("min_interval", MIN_INTERVAL)
        super().__init__(storage, **kwargs)
        self.api_key = api_key or os.environ.get("COMPANIES_HOUSE_API_KEY", "")
        if not self.api_key:
            raise ValueError("COMPANIES_HOUSE_API_KEY is not set")
        self.sic_codes = sic_codes
        self.location = location
        self.status = status
        self.incorporated_from = incorporated_from
        self.source_organization = "UK Companies House"
        self.default_sector = ", ".join(f"SIC {c}" for c in sic_codes)

    @property
    def state_key(self) -> str:
        return f"{self.source_organization}|{','.join(sorted(self.sic_codes))}|{self.location or ''}"

    def fetch_batch(self, cursor: str | None) -> tuple[list[dict[str, Any]], str | None]:
        start = int(cursor or 0)
        params: dict[str, Any] = {
            "sic_codes": ",".join(self.sic_codes),
            "size": PAGE_SIZE,
            "start_index": start,
            "company_status": self.status,
        }
        if self.location:
            params["location"] = self.location
        if self.incorporated_from:
            params["incorporated_from"] = self.incorporated_from
        data = self.get_json(BASE_URL, params=params, auth=(self.api_key, ""))
        items = data.get("items", [])
        hits = data.get("hits", 0)
        next_start = start + len(items)
        return items, str(next_start) if items and next_start < hits else None

    def to_raw(self, item: dict[str, Any]) -> dict[str, str]:
        addr = item.get("registered_office_address") or {}
        return {
            "company_name": item.get("company_name", ""),
            "city": addr.get("locality") or addr.get("region") or "",
            "industry_sector": ", ".join(f"SIC {c}" for c in item.get("sic_codes", [])),
        }
