"""Polite HTML fetcher: robots.txt compliance, per-host rate limiting, size caps, and disk cache."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Optional
from urllib import robotparser
from urllib.parse import urlparse

import httpx

USER_AGENT = os.environ.get("REGISTRY_KIT_USER_AGENT", "RegistryCollectorKit/0.1")
MAX_BYTES = 1_000_000
HOST_DELAY_S = 1.5
DEFAULT_CACHE = Path.cwd() / ".cache" / "pages"


class PoliteFetcher:
    def __init__(self, cache_dir: Optional[Path] = DEFAULT_CACHE) -> None:
        self._cache = Path(cache_dir) if cache_dir else None
        self._client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=8, follow_redirects=True)
        self._robots: dict[str, robotparser.RobotFileParser] = {}
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def close(self) -> None:
        self._client.close()

    def _allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._robots:
            rp = robotparser.RobotFileParser()
            try:
                resp = self._client.get(base + "/robots.txt")
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                elif resp.status_code in (401, 403):
                    rp.disallow_all = True
                else:
                    rp.parse([])
            except httpx.HTTPError:
                rp.disallow_all = True
            self._robots[base] = rp
        return self._robots[base].can_fetch(USER_AGENT, url)

    def _wait(self, host: str) -> None:
        with self._lock:
            wait = self._last.get(host, 0) + HOST_DELAY_S - time.monotonic()
            self._last[host] = time.monotonic() + max(wait, 0)
        if wait > 0:
            time.sleep(wait)

    def _cache_path(self, url: str) -> Optional[Path]:
        return self._cache / (hashlib.sha256(url.encode()).hexdigest() + ".json") if self._cache else None

    def get_html(self, url: str) -> Optional[tuple[str, str]]:
        """Return ``(final_url, html)`` or ``None`` when disallowed, non-HTML, or unreachable."""
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or "." not in parsed.netloc:
            return None
        cp = self._cache_path(url)
        if cp and cp.exists() and not os.environ.get("REGISTRY_KIT_REFRESH"):
            payload = json.loads(cp.read_text(encoding="utf-8"))
            return payload["url"], payload["html"]
        got = self._fetch(url)
        if got and cp:
            cp.parent.mkdir(parents=True, exist_ok=True)
            cp.write_text(json.dumps({"url": got[0], "html": got[1]}), encoding="utf-8")
        return got

    def _fetch(self, url: str) -> Optional[tuple[str, str]]:
        try:
            if not self._allowed(url):
                return None
            self._wait(urlparse(url).netloc)
            resp = self._client.get(url)
            if resp.status_code != 200 or "html" not in resp.headers.get("content-type", ""):
                return None
            return str(resp.url), resp.text[:MAX_BYTES]
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            return None
