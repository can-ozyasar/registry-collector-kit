"""Candidate domain generation, identity verification, and contact-page link selection."""
from __future__ import annotations

import re
import unicodedata
from typing import Optional
from urllib.parse import urljoin, urlparse

import tldextract
from bs4 import BeautifulSoup
from rapidfuzz import fuzz

_TLD = tldextract.TLDExtract(suffix_list_urls=())
LEGAL_FORMS = frozenset({
    "sarl", "sas", "sasu", "sa", "eurl", "sci", "snc", "scop", "gmbh", "ag", "ltd", "llc",
    "inc", "bv", "nv", "spa", "srl", "ab", "as", "oy", "pty", "plc", "co", "corp", "kg",
    "ug", "sl", "sau",
})
GENERIC = frozenset({"etablissements", "ets", "societe", "groupe", "the", "la", "le", "les", "de", "du", "des", "et"})
MAX_DOMAINS = 8
MIN_CORE_LEN = 6
LINK_RE = re.compile(r"contact|kontakt|impressum|mentions|legal|cgv|a-propos|about", re.I)
MAX_LINKS = 3


def fold_ascii(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).casefold()


def name_tokens(name: str) -> list[str]:
    stripped = re.sub(r"\([^)]*\)", " ", fold_ascii(name))
    return [tok for tok in re.findall(r"[a-z0-9]+", stripped) if tok not in LEGAL_FORMS]


def candidate_domains(name: str, tlds: list[str]) -> list[str]:
    toks = name_tokens(name)
    core = [t for t in toks if t not in GENERIC] or toks
    slugs: list[str] = []
    for variant in (toks, core):
        if variant:
            slugs.extend(["".join(variant), "-".join(variant)])
    slugs = list(dict.fromkeys(s for s in slugs if len(s) >= 3))
    return [f"{slug}.{tld}" for slug in slugs for tld in tlds][:MAX_DOMAINS]


def _visible(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"(?<=\d)[ .\u00a0](?=\d)", "", fold_ascii(text)))


def name_matches(text: str, name: str, legal_id: Optional[str]) -> bool:
    norm = _visible(text)
    lid = re.sub(r"\D", "", legal_id or "")
    if len(lid) >= 9 and lid in norm:
        return True
    core = " ".join(name_tokens(name))
    if len(core) < MIN_CORE_LEN:
        return False
    return core in norm or fuzz.partial_ratio(core, norm) >= 96


def select_links(html: str, base_url: str) -> list[str]:
    host = urlparse(base_url).netloc
    seen, out = set(), []
    for anchor in BeautifulSoup(html, "lxml").find_all("a", href=True):
        url = urljoin(base_url, anchor["href"]).split("#")[0]
        if urlparse(url).netloc != host or url in seen or url.rstrip("/") == base_url.rstrip("/"):
            continue
        if LINK_RE.search(urlparse(url).path):
            seen.add(url)
            out.append(url)
    return out[:MAX_LINKS]


def domain_similarity(domain: str, name: str) -> float:
    label = _TLD(domain).domain.replace("-", "")
    slug = "".join(name_tokens(name))
    if not label or not slug:
        return 0.0
    return fuzz.ratio(label, slug) if len(label) < 4 else fuzz.partial_ratio(label, slug)
