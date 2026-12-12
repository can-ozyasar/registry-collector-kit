"""Deterministic check that extracted values or quotes actually appear in source text."""
from __future__ import annotations

import re

_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip().casefold()


def quote_in_text(quote: str, text: str) -> bool:
    """Return True if ``quote`` matches inside ``text`` ignoring case and whitespace runs."""
    q = _norm(quote)
    return bool(q) and q in _norm(text)
