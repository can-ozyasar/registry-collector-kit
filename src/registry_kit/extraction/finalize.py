"""Uniform cleanup for extracted company rows: website scheme, E.164 phones, and role-only emails."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .contacts import clean_email, clean_phone, phone_kind
from .extract import is_role_local

FREEMAIL = frozenset({
    "gmail.com", "googlemail.com", "hotmail.com", "outlook.com", "live.com", "msn.com",
    "yahoo.com", "yahoo.fr", "yahoo.de", "yahoo.co.uk", "ymail.com", "icloud.com", "me.com",
    "aol.com", "proton.me", "protonmail.com", "gmx.de", "gmx.net", "web.de", "t-online.de",
    "freenet.de", "orange.fr", "wanadoo.fr", "free.fr", "sfr.fr", "laposte.net", "libero.it",
    "virgilio.it", "comcast.net", "att.net", "verizon.net", "sbcglobal.net", "bellsouth.net",
    "optonline.net", "bigpond.com", "telus.net", "rogers.com", "shaw.ca", "online.no", "live.no",
})
HOST_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$", re.I)


def normalize_website(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw or raw.lower().startswith(("mailto:", "tel:", "javascript:")):
        return ""
    url = raw if re.match(r"^https?://", raw, re.I) else "https://" + raw
    parsed = urlparse(url)
    return url if parsed.netloc and HOST_RE.match(parsed.netloc.split(":")[0]) else ""


def normalize_row(row: dict) -> dict:
    """Normalize website/email/phone fields and record drop reasons without guessing."""
    out, dropped = dict(row), []
    out["website"] = normalize_website(row.get("website", ""))

    email = clean_email(row.get("email", "")) if row.get("email") else None
    if row.get("email") and not email:
        dropped.append("email_invalid")
    elif email and email.rsplit("@", 1)[1] in FREEMAIL:
        email = None
        dropped.append("email_freemail")
    elif email and not is_role_local(email.split("@")[0]):
        email = None
        dropped.append("email_personal")
    out["email"] = email or ""

    region = row.get("country", "")
    fixed, mobile = "", ""
    for raw in (row.get("mobile_phone", ""), row.get("company_phone", "")):
        if not raw:
            continue
        e164 = clean_phone(raw, region)
        if not e164:
            dropped.append("phone_invalid")
        elif phone_kind(raw, region) == "mobile":
            mobile = mobile or e164
        else:
            fixed = fixed or e164
    out["mobile_phone"], out["company_phone"], out["_dropped"] = mobile, fixed, dropped
    return out
