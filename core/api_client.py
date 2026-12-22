"""HTTP client for doctorat.gouv.fr API with rate limiting and caching."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "https://app.doctorat.gouv.fr/api"
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "raw" / "cache"
USER_AGENT = "phd-agent/0.1 (academic research, polite bot)"
MIN_REQUEST_INTERVAL = 1.0  # seconds between requests


class DoctoratClient:
    """Rate-limited, caching client for doctorat.gouv.fr."""

    def __init__(self, use_cache: bool = True):
        self._last_request_time = 0.0
        self._use_cache = use_cache
        self._client = httpx.Client(
            base_url=BASE_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=30.0,
        )
        if use_cache:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def _rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_time
        if elapsed < MIN_REQUEST_INTERVAL:
            time.sleep(MIN_REQUEST_INTERVAL - elapsed)
        self._last_request_time = time.monotonic()

    def _cache_key(self, url: str, params: dict) -> str:
        raw = f"{url}|{json.dumps(params, sort_keys=True)}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def _get_cached(self, key: str) -> dict | None:
        if not self._use_cache:
            return None
        path = CACHE_DIR / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return None

    def _set_cached(self, key: str, data: dict) -> None:
        if self._use_cache:
            path = CACHE_DIR / f"{key}.json"
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get(self, path: str, params: dict | None = None, skip_cache: bool = False) -> dict:
        params = params or {}
        cache_key = self._cache_key(path, params)

        if not skip_cache:
            cached = self._get_cached(cache_key)
            if cached is not None:
                return cached

        self._rate_limit()
        resp = self._client.get(path, params=params)
        resp.raise_for_status()
        data = resp.json()

        self._set_cached(cache_key, data)
        return data

    def fetch_offers_page(self, page: int = 0, size: int = 50) -> dict:
        """Fetch a single page of offers."""
        return self.get(
            "/propositions-these",
            params={
                "page": page,
                "size": size,
                "sortField": "dateMiseEnLigne",
                "sortDirection": "DESC",
            },
            skip_cache=True,  # always fetch fresh for offers
        )

    def fetch_all_offers(self) -> list[dict[str, Any]]:
        """Fetch all offer pages, respecting rate limits."""
        all_offers: list[dict] = []
        page = 0

        while True:
            data = self.fetch_offers_page(page=page)
            content = data.get("content", [])
            all_offers.extend(content)

            total_pages = data.get("totalPages", 1)
            total_elements = data.get("totalElements", 0)
            is_last = data.get("last", True)

            print(f"  Page {page + 1}/{total_pages} — {len(content)} offers (total: {total_elements})")

            if is_last or page + 1 >= total_pages:
                break
            page += 1

        return all_offers

    def fetch_filters(self) -> dict:
        """Fetch filter options (cached)."""
        return self.get("/filters/all")

    def close(self) -> None:
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
