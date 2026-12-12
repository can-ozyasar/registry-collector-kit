"""Evidence-first record schema and candidate representation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

SECTORS: tuple[str, ...] = (
    "Construction Chemicals Distributors",
    "Paints & Coatings Distributors",
    "Building Materials Wholesalers",
    "Windows, Doors & Glass Systems",
    "Facade & Insulation Contractors",
    "Paints & Construction Chemicals Manufacturers",
    "Industrial Manufacturers",
    "Hardware & Professional Building Supplies Distributors",
)

ALLOWED_COUNTRIES: frozenset[str] = frozenset(
    "AL AD AT BA BE BG CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LI LT LU LV "
    "MC MD ME MK MT NL NO PL PT RO RS SE SI SK SM UA VA XK US CA AU".split()
)

EVIDENCE_FIELDS: tuple[str, ...] = ("website", "email", "address", "mobile_phone", "company_phone")


def is_allowed_country(code: str) -> bool:
    return code.upper() in ALLOWED_COUNTRIES


@dataclass(frozen=True)
class Candidate:
    """Normalized stage-0 registry record before website and contact enrichment."""

    name: str
    country: str
    legal_id: str
    activity_code: Optional[str]
    address: Optional[str]
    website: Optional[str]
    source_name: str
    source_url: str
    phone: Optional[str] = None
    email: Optional[str] = None
    confidence: Optional[float] = None
    provenance: Optional[str] = None
    mobile: Optional[str] = None


class CompanyRecord(BaseModel):
    """Strict output record requiring a verbatim evidence quote for every populated contact field."""

    model_config = ConfigDict(frozen=True)

    company_name: str
    website: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    mobile_phone: Optional[str] = None
    company_phone: Optional[str] = None
    sector: str
    country: str
    source_name: str
    source_url: str
    fetched_at: date
    evidence: dict[str, str] = {}

    @field_validator("sector")
    @classmethod
    def _one_sector(cls, value: str) -> str:
        if value not in SECTORS:
            raise ValueError("sector must be exactly one of the configured sectors")
        return value

    @field_validator("country")
    @classmethod
    def _scope(cls, value: str) -> str:
        if not is_allowed_country(value):
            raise ValueError(f"country {value!r} is outside allowed scope")
        return value.upper()

    @model_validator(mode="after")
    def _evidence_required(self) -> "CompanyRecord":
        for field_name in EVIDENCE_FIELDS:
            if getattr(self, field_name) and not self.evidence.get(field_name):
                raise ValueError(f"{field_name} is set without supporting evidence")
        return self
