"""Syntax-level email and E.164 phone validation utilities."""
from __future__ import annotations

from typing import Optional

import phonenumbers
from email_validator import EmailNotValidError, validate_email
from phonenumbers import NumberParseException, PhoneNumberType


def clean_email(raw: str) -> Optional[str]:
    try:
        return validate_email(raw.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return None


def _parse_phone(raw: str, region: str):
    try:
        parsed = phonenumbers.parse(raw, region)
    except NumberParseException:
        return None
    return parsed if phonenumbers.is_valid_number(parsed) else None


def clean_phone(raw: str, region: str) -> Optional[str]:
    parsed = _parse_phone(raw, region)
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164) if parsed else None


def phone_kind(raw: str, region: str) -> Optional[str]:
    """Return ``'mobile'``, ``'fixed'``, or ``None`` when ambiguous/unknown."""
    parsed = _parse_phone(raw, region)
    if not parsed:
        return None
    ptype = phonenumbers.number_type(parsed)
    return {PhoneNumberType.MOBILE: "mobile", PhoneNumberType.FIXED_LINE: "fixed"}.get(ptype)
