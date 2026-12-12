"""Deterministic structured contact extraction (JSON-LD, mailto/tel links, regex) with verbatim evidence."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

import phonenumbers
from bs4 import BeautifulSoup

from .contacts import clean_email, clean_phone, phone_kind

ROLE_WORDS = frozenset({
    "contact", "info", "infos", "information", "sales", "vente", "ventes", "commercial",
    "service", "accueil", "office", "mail", "hello", "kontakt", "bureau", "achat",
    "achats", "export", "admin", "agence", "devis", "direction", "support", "enquiries",
    "enquiry", "post", "secretariat", "marketing", "contato", "ventas", "oficina",
    "mailbox", "reception",
})
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


@dataclass
class ExtractedContacts:
    emails: list[tuple[str, str]] = field(default_factory=list)
    mobiles: list[tuple[str, str]] = field(default_factory=list)
    fixed: list[tuple[str, str]] = field(default_factory=list)


def is_role_local(local: str) -> bool:
    return re.split(r"[._-]", local.lower())[0] in ROLE_WORDS


def on_site_domain(email: str, domain: str) -> bool:
    host = email.rsplit("@", 1)[1]
    if host.startswith("www."):
        return False
    return host == domain or host.endswith("." + domain)


def _jsonld_values(soup: BeautifulSoup, key: str):
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, TypeError):
            continue
        for node in data if isinstance(data, list) else [data]:
            val = node.get(key) if isinstance(node, dict) else None
            if isinstance(val, str):
                yield val


def extract_contacts(html: str, site_domain: str, region: str) -> ExtractedContacts:
    """Extract role emails and E.164 phones verified verbatim in ``html``."""
    soup = BeautifulSoup(html, "lxml")
    raw_emails: list[str] = []
    raw_phones: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if href.lower().startswith("mailto:"):
            raw_emails.append(unquote(href[7:]).split("?")[0])
        elif href.lower().startswith("tel:"):
            raw_phones.append(unquote(href[4:]))

    raw_emails += list(_jsonld_values(soup, "email")) + EMAIL_RE.findall(soup.get_text(" "))
    raw_phones += list(_jsonld_values(soup, "telephone"))
    raw_phones += [m.raw_string for m in phonenumbers.PhoneNumberMatcher(soup.get_text(" "), region)]

    out = ExtractedContacts()
    seen_e: set[str] = set()
    seen_p: set[str] = set()
    for raw in raw_emails:
        cleaned = clean_email(raw)
        if cleaned and cleaned not in seen_e and is_role_local(cleaned.split("@")[0]) and on_site_domain(cleaned, site_domain) and raw.strip() in html:
            seen_e.add(cleaned)
            out.emails.append((cleaned, raw.strip()))

    for raw in raw_phones:
        raw_s = raw.strip()
        cleaned_p = clean_phone(raw_s, region)
        if not cleaned_p or cleaned_p in seen_p or raw_s not in html:
            continue
        seen_p.add(cleaned_p)
        target = out.mobiles if phone_kind(raw_s, region) == "mobile" else out.fixed
        target.append((cleaned_p, raw_s))
    return out
