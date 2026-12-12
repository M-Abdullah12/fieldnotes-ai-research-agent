from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from urllib.parse import urldefrag, urlsplit, urlunsplit

TOKEN_RE = re.compile(r"[a-z0-9]+(?:['-][a-z0-9]+)*", re.IGNORECASE)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "how", "in", "is", "it", "of", "on", "or", "that", "the", "this",
    "to", "was", "what", "when", "where", "which", "who", "why", "with",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Source URL must use HTTP or HTTPS.")
    if parsed.username or parsed.password:
        raise ValueError("Source URLs must not contain credentials.")
    hostname = parsed.hostname.lower()
    display_host = f"[{hostname}]" if ":" in hostname else hostname
    port = parsed.port
    netloc = display_host if port is None or (port == 80 and parsed.scheme == "http") or (
        port == 443 and parsed.scheme == "https"
    ) else f"{display_host}:{port}"
    clean = urlunsplit((parsed.scheme.lower(), netloc, parsed.path or "/", parsed.query, ""))
    return urldefrag(clean)[0]


def tokenize(text: str) -> list[str]:
    return [
        token.lower()
        for token in TOKEN_RE.findall(text or "")
        if token.lower() not in STOP_WORDS and len(token) > 1
    ]


def select_excerpt(query: str, text: str, limit: int = 900) -> str:
    sentences = [sentence.strip() for sentence in SENTENCE_RE.split(text or "") if sentence.strip()]
    if not sentences:
        return ""
    query_terms = set(tokenize(query))
    if not query_terms:
        return " ".join(sentences)[:limit]
    ranked = sorted(
        enumerate(sentences),
        key=lambda item: (
            len(query_terms.intersection(tokenize(item[1])))
            / max(len(query_terms), 1),
            -item[0],
        ),
        reverse=True,
    )
    selected: list[str] = []
    length = 0
    for _, sentence in ranked:
        if not query_terms.intersection(tokenize(sentence)):
            continue
        if length + len(sentence) + 1 > limit:
            continue
        selected.append(sentence)
        length += len(sentence) + 1
        if length >= limit * 0.75:
            break
    if not selected:
        selected = sentences[:2]
    return " ".join(selected)[:limit]


@dataclass
class SourceRecord:
    id: str
    url: str
    title: str
    domain: str
    evidence_excerpt: str
    retrieved_at: str
    text: str
    published_date: str = ""
    metadata_source: str = "Fetched webpage"
    status: str = "retrieved"

    def public_dict(self, include_text: bool = False) -> dict[str, str]:
        fields = asdict(self)
        if not include_text:
            fields.pop("text")
        return fields


class SourceRegistry:
    def __init__(self) -> None:
        self._by_url: dict[str, SourceRecord] = {}
        self._by_id: dict[str, SourceRecord] = {}

    def get(self, url: str) -> SourceRecord | None:
        try:
            return self._by_url.get(normalize_url(url))
        except (ValueError, TypeError):
            return None

    def get_by_id(self, source_id: str) -> SourceRecord | None:
        return self._by_id.get(source_id)

    def register(
        self,
        url: str,
        title: str,
        text: str,
        query: str,
        published_date: str = "",
        metadata_source: str = "Fetched webpage",
        status: str = "retrieved",
    ) -> SourceRecord:
        canonical_url = normalize_url(url)
        existing = self._by_url.get(canonical_url)
        excerpt = select_excerpt(query, text)
        domain = urlsplit(canonical_url).hostname or "unknown"
        if existing:
            if title and (not existing.title or existing.title == "Untitled source"):
                existing.title = title[:300]
            fetched_page = metadata_source == "Fetched webpage"
            if text and (fetched_page or len(text) > len(existing.text)):
                existing.text = text[:20_000]
                existing.evidence_excerpt = excerpt
                existing.retrieved_at = utc_now()
                existing.metadata_source = metadata_source
                existing.status = status
            if published_date and not existing.published_date:
                existing.published_date = published_date
            return existing

        source_id = f"S{len(self._by_id) + 1}"
        record = SourceRecord(
            id=source_id,
            url=canonical_url,
            title=(title or "Untitled source")[:300],
            domain=domain,
            evidence_excerpt=excerpt,
            retrieved_at=utc_now(),
            text=(text or "")[:20_000],
            published_date=published_date,
            metadata_source=metadata_source,
            status=status,
        )
        self._by_url[canonical_url] = record
        self._by_id[source_id] = record
        return record

    def all(self) -> list[SourceRecord]:
        return list(self._by_id.values())


def rank_sources(query: str, sources: list[SourceRecord], limit: int = 8) -> list[tuple[float, SourceRecord]]:
    query_terms = set(tokenize(query))
    if not query_terms:
        return [(0.0, source) for source in sources[:limit]]

    document_terms = [set(tokenize(f"{source.title} {source.text}")) for source in sources]
    scores: list[tuple[float, SourceRecord]] = []
    count = max(len(sources), 1)
    for source, terms in zip(sources, document_terms):
        score = 0.0
        title_terms = set(tokenize(source.title))
        for term in query_terms.intersection(terms):
            frequency = sum(1 for token in tokenize(source.text) if token == term)
            document_frequency = sum(1 for other in document_terms if term in other)
            inverse_frequency = math.log(1 + (count - document_frequency + 0.5) / (document_frequency + 0.5))
            score += (1 + math.log1p(frequency)) * inverse_frequency
            if term in title_terms:
                score += 1.5
        if score:
            scores.append((score, source))
    return sorted(scores, key=lambda item: item[0], reverse=True)[:limit]
