"""Config-driven HTML directory scraper (CSS selector + @attr syntax)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .base import BaseChamberScraper
from .models import clean_text


@dataclass(frozen=True)
class SiteConfig:
    """Declarative site definition using ``"css selector"`` or ``"css selector@attr"``."""

    source_organization: str
    country: str
    start_url: str
    item_selector: str
    fields: dict[str, str]
    next_page_selector: str | None = None
    industry_sector: str = ""
    max_pages: int = 500
    jitter: tuple[float, float] = (2.0, 4.0)

    @classmethod
    def from_json(cls, path: Path | str) -> "SiteConfig":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        data = {k: v for k, v in data.items() if not k.startswith("_")}
        if "jitter" in data:
            data["jitter"] = tuple(data["jitter"])
        return cls(**data)


def _split_selector(spec: str) -> tuple[str, str | None]:
    css, _, attr = spec.rpartition("@")
    return (css.strip(), attr.strip()) if css else (spec.strip(), None)


def _extract(node: Tag, spec: str, base_url: str) -> str:
    css, attr = _split_selector(spec)
    target = node.select_one(css) if css else node
    if target is None:
        return ""
    if attr is None:
        return clean_text(target.get_text(" "))
    value = clean_text(target.get(attr, ""))
    if attr == "href" and value and not value.lower().startswith(("mailto:", "tel:", "www.")):
        return urljoin(base_url, value)
    return value


class GenericChamberScraper(BaseChamberScraper):
    def __init__(self, storage, config: SiteConfig, **kwargs) -> None:
        kwargs.setdefault("max_pages", config.max_pages)
        kwargs.setdefault("jitter", config.jitter)
        super().__init__(
            storage,
            source_organization=config.source_organization,
            country=config.country,
            default_sector=config.industry_sector,
            **kwargs,
        )
        self.config = config

    @property
    def start_url(self) -> str:
        return self.config.start_url

    def parse_items(self, html: str, url: str) -> list[dict]:
        soup = BeautifulSoup(html, "lxml")
        items = soup.select(self.config.item_selector)
        return [{name: _extract(item, spec, url) for name, spec in self.config.fields.items()} for item in items]

    def next_page_url(self, html: str, url: str) -> str | None:
        if not self.config.next_page_selector:
            return None
        css, attr = _split_selector(self.config.next_page_selector)
        link = BeautifulSoup(html, "lxml").select_one(css)
        if link is None or "disabled" in " ".join(link.get("class", [])).lower():
            return None
        href = clean_text(link.get(attr or "href", ""))
        return urljoin(url, href) if href and not href.startswith("#") else None
