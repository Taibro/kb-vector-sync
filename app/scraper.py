"""Fetch published articles via the Zendesk Help Center API (public, no auth required)."""
from __future__ import annotations

import logging
import time
from typing import Iterator

import requests

log = logging.getLogger("scraper")


class ZendeskClient:
    """Minimal Zendesk Help Center API client with cursor pagination and backoff retries."""

    def __init__(self, base_url: str, locale: str = "en-us", timeout: int = 30):
        self.base = base_url.rstrip("/")
        self.locale = locale
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "kb-sync/1.0 (take-home project)"

    def _get(self, url: str, params: dict | None = None, retries: int = 5) -> dict:
        for attempt in range(retries):
            try:
                r = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                log.warning("GET %s network error (%s), retry %d/%d", url, exc, attempt + 1, retries)
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After", 2 ** attempt))
                log.warning("429 rate limited, sleeping %ss", wait)
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                log.warning("HTTP %d from %s, retry %d/%d", r.status_code, url, attempt + 1, retries)
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError(f"GET {url} failed after {retries} attempts")

    def _paginate(self, path: str, key: str) -> Iterator[dict]:
        """Cursor pagination: page[size]=100, following links.next while meta.has_more."""
        url: str | None = f"{self.base}/api/v2/help_center/{self.locale}/{path}"
        params: dict | None = {"page[size]": 100}
        while url:
            data = self._get(url, params)
            yield from data[key]
            meta, links = data.get("meta") or {}, data.get("links") or {}
            url = links.get("next") if meta.get("has_more") else None
            params = None  # links.next already encodes cursor query parameters

    def iter_articles(self) -> Iterator[dict]:
        """Iterate over all articles in the configured locale."""
        yield from self._paginate("articles.json", "articles")

    def sections(self) -> dict[int, str]:
        """Return a mapping of section_id -> section name."""
        return {s["id"]: s["name"] for s in self._paginate("sections.json", "sections")}
