"""Company record schema and field normalization for chamber/directory scraping."""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$", re.I)


class ValidationError(ValueError):
    """Raised when a record misses a required field."""


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_website(value: Any) -> str | None:
    text = clean_text(value)
    if not text or " " in text:
        return None
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text.lstrip("/")
    parsed = urlparse(text)
    host = (parsed.hostname or "").encode("idna").decode("ascii", "ignore")
    return text if host and _HOST_RE.match(host) else None


def normalize_email(value: Any) -> str | None:
    text = re.sub(r"^mailto:", "", clean_text(value), flags=re.I).split("?")[0].lower()
    return text if _EMAIL_RE.match(text) else None


def normalize_phone(value: Any) -> str | None:
    text = re.sub(r"^tel:", "", clean_text(value), flags=re.I)
    text = re.sub(r"[^\d+()\-\s./]", "", text).strip()
    return text if len(re.sub(r"\D", "", text)) >= 6 else None


@dataclass(frozen=True)
class Company:
    company_name: str
    country: str
    industry_sector: str
    source_organization: str
    city: str | None = None
    website: str | None = None
    phone: str | None = None
    email: str | None = None
    scraped_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @classmethod
    def from_raw(cls, raw: Mapping[str, Any], defaults: Mapping[str, str] | None = None) -> Company:
        """Build a validated Company; invalid optional fields are cleared rather than failing the row."""
        merged = {**(defaults or {}), **{k: v for k, v in raw.items() if clean_text(v)}}
        name = clean_text(merged.get("company_name"))
        country = clean_text(merged.get("country"))
        source = clean_text(merged.get("source_organization"))
        if not (name and country and source):
            raise ValidationError(
                f"missing required field(s): name={name!r} country={country!r} source={source!r}"
            )
        for key, normalizer in (("website", normalize_website), ("email", normalize_email), ("phone", normalize_phone)):
            if clean_text(merged.get(key)) and normalizer(merged.get(key)) is None:
                log.debug("dropping invalid %s %r for %s", key, merged.get(key), name)
        return cls(
            company_name=name,
            country=country,
            industry_sector=clean_text(merged.get("industry_sector")),
            source_organization=source,
            city=clean_text(merged.get("city")) or None,
            website=normalize_website(merged.get("website")),
            phone=normalize_phone(merged.get("phone")),
            email=normalize_email(merged.get("email")),
        )

    @property
    def dedupe_key(self) -> str:
        return "|".join((
            self.source_organization.lower(),
            self.country.lower(),
            self.company_name.lower(),
            (self.city or "").lower(),
        ))

    def as_row(self) -> dict[str, Any]:
        row = asdict(self)
        row["scraped_at"] = self.scraped_at.isoformat(timespec="seconds")
        return row


COMPANY_FIELDS: tuple[str, ...] = tuple(Company.__dataclass_fields__)
