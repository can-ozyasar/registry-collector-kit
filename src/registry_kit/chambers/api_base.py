"""Base class for cursor-paginated official REST API company sources."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .base import FetchError, RunStats
from .models import Company, ValidationError
from .storage import Storage


class BaseApiSource(ABC):
    """Template: cursor-paginated JSON API -> ``Company`` records -> ``Storage``."""

    source_organization: str
    country: str
    default_sector: str = ""

    def __init__(
        self,
        storage: Storage,
        *,
        session: requests.Session | None = None,
        min_interval: float = 0.0,
        max_pages: int = 10_000,
        resume: bool = False,
        timeout: float = 30.0,
    ) -> None:
        self.storage = storage
        self.min_interval = min_interval
        self.max_pages = max_pages
        self.resume = resume
        self.timeout = timeout
        self.log = logging.getLogger(f"{__name__}.{type(self).__name__}")
        self.session = session or self._build_session()
        self._last_request = 0.0

    @staticmethod
    def _build_session() -> requests.Session:
        session = requests.Session()
        retry = Retry(
            total=4,
            backoff_factor=2.0,
            respect_retry_after_header=True,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
        )
        session.mount("https://", HTTPAdapter(max_retries=retry))
        return session

    @property
    def state_key(self) -> str:
        return self.source_organization

    @abstractmethod
    def fetch_batch(self, cursor: str | None) -> tuple[list[dict[str, Any]], str | None]: ...

    @abstractmethod
    def to_raw(self, item: dict[str, Any]) -> dict[str, str]: ...

    def get_json(
        self,
        url: str,
        *,
        params: dict | None = None,
        headers: dict | None = None,
        auth: tuple[str, str] | None = None,
    ) -> dict:
        wait = self.min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = self.session.get(url, params=params, headers=headers, auth=auth, timeout=self.timeout)
            self._last_request = time.monotonic()
            if resp.status_code == 404:
                return {}
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as exc:
            raise FetchError(f"{url}: {exc}") from exc

    def run(self) -> RunStats:
        stats = RunStats()
        cursor = self.storage.get_resume_url(self.state_key) if self.resume else None
        defaults = {
            "country": self.country,
            "industry_sector": self.default_sector,
            "source_organization": self.source_organization,
        }
        try:
            while stats.pages < self.max_pages:
                try:
                    items, next_cursor = self.fetch_batch(cursor)
                except FetchError as exc:
                    stats.stopped_reason = f"fetch failed: {exc}"
                    return stats
                companies: list[Company] = []
                for item in items:
                    try:
                        companies.append(Company.from_raw(self.to_raw(item), defaults))
                    except ValidationError:
                        stats.invalid += 1
                saved = self.storage.save(companies)
                stats.pages += 1
                stats.parsed += len(companies)
                stats.saved += saved
                stats.last_url = str(cursor)
                if not next_cursor or not items:
                    self.storage.clear_resume_url(self.state_key)
                    return stats
                self.storage.set_resume_url(self.state_key, next_cursor)
                cursor = next_cursor
            stats.stopped_reason = f"max_pages ({self.max_pages}) reached"
        except KeyboardInterrupt:
            stats.stopped_reason = "interrupted"
        return stats
