from __future__ import annotations

import os
import logging
import socket
from collections import deque
from urllib.parse import urlsplit

import requests

from .crawler import PoliteCrawler, extract_page, is_public_http_url
from .evidence import SourceRecord, SourceRegistry, rank_sources

OPENALEX_WORKS_URL = "https://api.openalex.org/works"
MAX_OPENALEX_RESULTS = 5
MAX_CRAWLED_PAGES = 10
MAX_TOOL_SOURCES = 10
MAX_TOTAL_SOURCES = 40
logger = logging.getLogger(__name__)


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not isinstance(inverted_index, dict):
        return ""
    positions: dict[int, str] = {}
    for word, indices in inverted_index.items():
        if not isinstance(word, str) or not isinstance(indices, list):
            continue
        for index in indices:
            if isinstance(index, int) and index >= 0:
                positions[index] = word
    return " ".join(positions[index] for index in sorted(positions))


class CustomDiscovery:
    """URL discovery via a scholarly dataset and user-authorized seed-site crawling."""

    def __init__(
        self,
        crawler: PoliteCrawler | None = None,
        session: requests.Session | None = None,
        openalex_api_key: str | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.crawler = crawler or PoliteCrawler()
        self.session = session or requests.Session()
        self.openalex_api_key = openalex_api_key or os.getenv("OPENALEX_API_KEY", "")
        self.timeout_seconds = timeout_seconds

    def _search_openalex(self, query: str) -> list[dict]:
        params: dict[str, str | int] = {"search": query, "per-page": MAX_OPENALEX_RESULTS}
        if self.openalex_api_key:
            params["api_key"] = self.openalex_api_key
        response = self.session.get(
            OPENALEX_WORKS_URL,
            params=params,
            headers={"User-Agent": "FieldnotesResearchAgent/1.0"},
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        return payload.get("results", []) if isinstance(payload, dict) else []

    @staticmethod
    def _work_url(work: dict) -> str:
        primary = work.get("primary_location") or {}
        landing = primary.get("landing_page_url")
        if isinstance(landing, str) and landing.startswith(("http://", "https://")):
            return landing
        doi = work.get("doi")
        return doi if isinstance(doi, str) and doi.startswith(("http://", "https://")) else ""

    def search(
        self,
        query: str,
        seed_urls: list[str],
        registry: SourceRegistry,
        on_progress=lambda _event: None,
    ) -> dict:
        warnings: list[str] = []
        discovered_urls: list[str] = []
        on_progress({"stage": "searching", "message": f"Finding scholarly records for: {query}", "query": query})
        try:
            works = self._search_openalex(query)
        except requests.RequestException as error:
            works = []
            logger.warning("OpenAlex discovery failed (%s).", error.__class__.__name__)
            warnings.append(f"OpenAlex discovery failed ({error.__class__.__name__}).")

        for work in works:
            if len(registry.all()) >= MAX_TOTAL_SOURCES:
                warnings.append("Source registry limit reached.")
                break
            url = self._work_url(work)
            resolver = getattr(self.crawler, "resolver", socket.getaddrinfo)
            if not url or not is_public_http_url(url, resolver):
                continue
            abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
            title = str(work.get("title") or "Untitled scholarly work")
            source = registry.register(
                url=url,
                title=title,
                text=abstract,
                query=query,
                published_date=str(work.get("publication_date") or ""),
                metadata_source="OpenAlex indexed abstract",
                status="indexed_record",
            )
            if url not in discovered_urls:
                discovered_urls.append(url)
            on_progress({"stage": "reviewing", "message": f"Discovered {source.title}", "source": source.public_dict()})

        seeds = [*seed_urls, *discovered_urls]
        queue: deque[tuple[str, str]] = deque()
        seen: set[str] = set()
        for seed in seeds:
            if not isinstance(seed, str) or not seed.strip():
                continue
            try:
                normalized = self._normalize_seed(seed)
            except ValueError:
                warnings.append("Skipped an invalid seed URL.")
                continue
            host = (urlsplit(normalized).hostname or "").lower()
            key = f"{host}\n{normalized}"
            if key not in seen:
                seen.add(key)
                queue.append((normalized, host))

        crawled = 0
        while queue and crawled < MAX_CRAWLED_PAGES:
            url, seed_host = queue.popleft()
            if len(registry.all()) >= MAX_TOTAL_SOURCES:
                warnings.append("Source registry limit reached.")
                break
            existing_source = registry.get(url)
            if existing_source and existing_source.metadata_source == "Fetched webpage":
                continue
            on_progress({"stage": "reviewing", "message": f"Checking robots.txt and fetching {url}", "url": url})
            fetched = self.crawler.fetch(url)
            crawled += 1
            if fetched.status != "ok":
                if fetched.status not in {"blocked_robots", "blocked_host"}:
                    warnings.append(f"{fetched.url}: {fetched.message or fetched.status}.")
                continue

            page = extract_page(fetched.html, fetched.url)
            source = registry.register(
                url=page.url,
                title=page.title,
                text=page.text,
                query=query,
                published_date=page.published_date,
                metadata_source="Fetched webpage",
                status="retrieved",
            )
            if source.url not in discovered_urls:
                discovered_urls.append(source.url)
            on_progress({"stage": "evidence", "message": f"Extracted text from {source.title}", "source": source.public_dict()})

            for link in page.links:
                if (urlsplit(link).hostname or "").lower() != seed_host:
                    continue
                key = f"{seed_host}\n{link}"
                if key not in seen and len(seen) < MAX_CRAWLED_PAGES * 12:
                    seen.add(key)
                    queue.append((link, seed_host))

        ranked = rank_sources(query, registry.all(), limit=MAX_TOOL_SOURCES)
        return {
            "query": query,
            "sources": [source.public_dict() for _, source in ranked],
            "warnings": warnings,
            "pages_crawled": crawled,
            "discovery": "OpenAlex indexed scholarly records and same-site seed crawling",
        }

    @staticmethod
    def _normalize_seed(value: str) -> str:
        from .evidence import normalize_url

        normalized = normalize_url(value)
        if not urlsplit(normalized).hostname:
            raise ValueError("Seed URL has no host.")
        return normalized
