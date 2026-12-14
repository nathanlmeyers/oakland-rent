"""Minimal Firecrawl v2 client: fetch raw HTML for a URL with retries and an on-disk cache."""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

import requests

API_URL = "https://api.firecrawl.dev/v2/scrape"
CACHE_DIR = Path(os.environ.get("SCRAPER_CACHE_DIR", ".cache/firecrawl"))


class FirecrawlError(RuntimeError):
    pass


def _load_dotenv() -> None:
    env = Path(".env")
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def api_key() -> str:
    _load_dotenv()
    key = os.environ.get("FIRECRAWL_API_KEY")
    if not key:
        raise FirecrawlError("FIRECRAWL_API_KEY is not set (env or .env)")
    return key


def fetch_html(url: str, *, wait_for_ms: int = 4000, retries: int = 3, use_cache: bool = False) -> str:
    """Return the raw HTML for `url` via Firecrawl. `use_cache` reuses a local copy (dev only)."""
    cache_file = CACHE_DIR / (hashlib.sha1(url.encode()).hexdigest() + ".html")
    if use_cache and cache_file.exists():
        return cache_file.read_text()

    payload = {"url": url, "formats": ["rawHtml"], "waitFor": wait_for_ms, "onlyMainContent": False}
    headers = {"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json"}
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            r = requests.post(API_URL, json=payload, headers=headers, timeout=120)
            if r.status_code == 429:
                time.sleep(10 * (attempt + 1))
                continue
            r.raise_for_status()
            body = r.json()
            if not body.get("success"):
                raise FirecrawlError(f"scrape failed: {body}")
            html = body["data"].get("rawHtml") or ""
            if not html:
                raise FirecrawlError("empty rawHtml")
            if use_cache:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(html)
            return html
        except (requests.RequestException, FirecrawlError, KeyError, ValueError) as e:  # noqa: PERF203
            last_err = e
            time.sleep(3 * (attempt + 1))
    raise FirecrawlError(f"giving up on {url}: {last_err}")
