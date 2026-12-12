"""Abstract base scraper: session management, retry, jitter, robots.txt, and pagination loop."""
from __future__ import annotations

import logging
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .models import Company, ValidationError
from .storage import Storage

USER_AGENTS: tuple[str, ...] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
)


class FetchError(RuntimeError):
    """A page could not be fetched after all retries."""


@dataclass
class RunStats:
    pages: int = 0
    parsed: int = 0
    invalid: int = 0
    saved: int = 0
    stopped_reason: str = "completed"
    last_url: str | None = None


class BaseChamberScraper(ABC):
    """Template: ``run()`` = ``fetch_page -> parse_items -> clean_data -> save`` per page."""

    def __init__(
        self,
        storage: Storage,
        *,
        source_organization: str,
        country: str,
        default_sector: str = "",
        max_pages: int = 500,
        jitter: tuple[float, float] = (2.0, 4.0),
        timeout: float = 20.0,
        max_retries: int = 3,
        respect_robots: bool = True,
        resume: bool = False,
    ) -> None:
        self.storage = storage
        self.source_organization = source_organization
        self.country = country
        self.default_sector = default_sector
        self.max_pages = max_pages
        self.jitter = jitter
        self.timeout = timeout
        self.respect_robots = respect_robots
        self.resume = resume
        self.log = logging.getLogger(f"{__name__}.{type(self).__name__}")
        self._robots: dict[str, RobotFileParser | None] = {}
        self.session = self._build_session(max_retries)

    @property
    @abstractmethod
    def start_url(self) -> str: ...

    @abstractmethod
    def parse_items(self, html: str, url: str) -> list[dict]: ...

    @abstractmethod
    def next_page_url(self, html: str, url: str) -> str | None: ...

    def _build_session(self, max_retries: int) -> requests.Session:
        session = requests.Session()
        retry = Retry(
            total=max_retries,
            backoff_factor=1.5,
            respect_retry_after_header=True,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET", "HEAD"),
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        return session

    def fetch_page(self, url: str) -> str:
        headers = {
            "User-Agent": random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,de;q=0.7,fr;q=0.6",
        }
        try:
            resp = self.session.get(url, headers=headers, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise FetchError(f"{url}: {exc}") from exc
        if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
            resp.encoding = resp.apparent_encoding
        return resp.text

    def clean_data(self, raw_items: list[dict]) -> tuple[list[Company], int]:
        defaults = {
            "country": self.country,
            "industry_sector": self.default_sector,
            "source_organization": self.source_organization,
        }
        companies: list[Company] = []
        invalid = 0
        for raw in raw_items:
            try:
                companies.append(Company.from_raw(raw, defaults))
            except ValidationError as exc:
                invalid += 1
                self.log.warning("skipping invalid record: %s", exc)
        return companies, invalid

    def save(self, companies: list[Company]) -> int:
        return self.storage.save(companies)

    def _allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlparse(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser = RobotFileParser()
            try:
                resp = self.session.get(f"{origin}/robots.txt", timeout=self.timeout, headers={"User-Agent": USER_AGENTS[0]})
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                    self._robots[origin] = parser
                else:
                    self._robots[origin] = None
            except requests.RequestException as exc:
                self.log.warning("robots.txt unreachable for %s (%s); proceeding", origin, exc)
                self._robots[origin] = None
        parser = self._robots[origin]
        return parser is None or parser.can_fetch("*", url)

    def _sleep_jitter(self) -> None:
        time.sleep(random.uniform(*self.jitter))

    def run(self) -> RunStats:
        stats = RunStats()
        url = self.storage.get_resume_url(self.source_organization) if self.resume else None
        url = url or self.start_url
        visited: set[str] = set()

        try:
            while url and stats.pages < self.max_pages:
                if url in visited:
                    stats.stopped_reason = "pagination loop detected"
                    break
                visited.add(url)
                stats.last_url = url
                if not self._allowed(url):
                    stats.stopped_reason = "blocked by robots.txt"
                    return stats
                try:
                    html = self.fetch_page(url)
                except FetchError as exc:
                    stats.stopped_reason = f"fetch failed: {exc}"
                    return stats

                companies, invalid = self.clean_data(self.parse_items(html, url))
                saved = self.save(companies)
                stats.pages += 1
                stats.parsed += len(companies)
                stats.invalid += invalid
                stats.saved += saved

                next_url = self.next_page_url(html, url)
                if not companies and not next_url:
                    stats.stopped_reason = "no items found (selectors may be stale)"
                    break
                if next_url:
                    self.storage.set_resume_url(self.source_organization, next_url)
                    self._sleep_jitter()
                url = next_url
            else:
                if url:
                    stats.stopped_reason = f"max_pages ({self.max_pages}) reached"
            if url is None:
                self.storage.clear_resume_url(self.source_organization)
        except KeyboardInterrupt:
            stats.stopped_reason = "interrupted"
        finally:
            self.session.close()
        return stats
