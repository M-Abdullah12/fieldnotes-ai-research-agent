from __future__ import annotations

import ipaddress
import logging
import os
import socket
import time
from dataclasses import dataclass
from threading import Lock
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from .evidence import normalize_url

MAX_RESPONSE_BYTES = 1_000_000
MAX_PAGE_CHARS = 20_000
MAX_ROBOTS_BYTES = 256_000
MAX_REDIRECTS = 4
CHALLENGE_MARKERS = (
    "captcha",
    "verify you are human",
    "unusual traffic",
    "automated requests",
    "security challenge",
    "access denied",
)
logger = logging.getLogger(__name__)


@dataclass
class PageResult:
    url: str
    status: str
    status_code: int | None = None
    html: str = ""
    message: str = ""


@dataclass
class ExtractedPage:
    url: str
    title: str
    text: str
    links: list[str]
    published_date: str = ""


def is_public_http_url(value: str, resolver=socket.getaddrinfo) -> bool:
    try:
        normalized = normalize_url(value)
        parsed = urlsplit(normalized)
        allowed_port = 80 if parsed.scheme == "http" else 443
        if parsed.port is not None and parsed.port != allowed_port:
            return False
        host = parsed.hostname
        if not host or host.lower() == "localhost" or host.lower().endswith(
            (".localhost", ".local", ".internal", ".test", ".invalid", ".example")
        ):
            return False
        addresses = resolver(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        if not addresses:
            return False
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0].split("%")[0])
            if not ip.is_global:
                return False
        return True
    except (OSError, ValueError, TypeError):
        return False


def extract_page(html: str, url: str, max_chars: int = MAX_PAGE_CHARS) -> ExtractedPage:
    soup = BeautifulSoup(html, "html.parser")
    for element in soup(["script", "style", "noscript", "svg", "template", "nav", "footer", "header"]):
        element.decompose()

    title = ""
    if soup.title and soup.title.get_text(strip=True):
        title = soup.title.get_text(" ", strip=True)
    if not title:
        heading = soup.find("h1")
        title = heading.get_text(" ", strip=True) if heading else "Untitled source"

    date = ""
    for name in ("article:published_time", "datePublished", "pubdate"):
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        if tag and tag.get("content"):
            date = str(tag["content"])[:40]
            break

    body = soup.body or soup
    text = " ".join(body.stripped_strings)
    text = text[:max_chars]
    base_host = (urlsplit(url).hostname or "").lower()
    links: list[str] = []
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        candidate = urljoin(url, str(anchor["href"]))
        try:
            candidate = normalize_url(candidate)
        except ValueError:
            continue
        if (urlsplit(candidate).hostname or "").lower() != base_host or candidate in seen:
            continue
        seen.add(candidate)
        links.append(candidate)

    return ExtractedPage(url=url, title=title[:300], text=text, links=links[:100], published_date=date)


class PoliteCrawler:
    def __init__(
        self,
        session: requests.Session | None = None,
        user_agent: str | None = None,
        delay_seconds: float = 1.0,
        timeout_seconds: float = 12.0,
        blocked_domains: set[str] | None = None,
        resolver=socket.getaddrinfo,
        sleeper=time.sleep,
    ) -> None:
        self.session = session or requests.Session()
        self.user_agent = user_agent or os.getenv(
            "CRAWLER_USER_AGENT", "FieldnotesResearchBot/1.0 (polite public-web research)"
        )
        self.delay_seconds = max(delay_seconds, 0)
        self.timeout_seconds = timeout_seconds
        configured_blocked = {
            host.strip().lower()
            for host in os.getenv("CRAWLER_BLOCKED_DOMAINS", "").split(",")
            if host.strip()
        }
        self.blocked_domains = configured_blocked | {host.lower() for host in (blocked_domains or set())}
        self.resolver = resolver
        self.sleeper = sleeper
        self._robots: dict[str, tuple[RobotFileParser | None, str]] = {}
        self._last_request: dict[str, float] = {}
        self._lock = Lock()

    def _domain_blocked(self, hostname: str) -> bool:
        hostname = hostname.lower()
        return any(hostname == domain or hostname.endswith(f".{domain}") for domain in self.blocked_domains)

    def _host_allowed(self, url: str) -> bool:
        host = urlsplit(url).hostname or ""
        return not self._domain_blocked(host) and is_public_http_url(url, self.resolver)

    def _origin(self, url: str) -> str:
        parsed = urlsplit(url)
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://{parsed.hostname}{port}"

    def _get_robots(self, url: str) -> tuple[RobotFileParser | None, str]:
        origin = self._origin(url)
        if origin in self._robots:
            return self._robots[origin]
        robots_url = f"{origin}/robots.txt"
        if not self._host_allowed(robots_url):
            result = (None, "blocked")
            self._robots[origin] = result
            return result
        try:
            response = self.session.get(
                robots_url,
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout_seconds,
                allow_redirects=False,
                stream=True,
            )
            status = response.status_code
            if status == 404:
                result = (None, "allow")
            elif status == 200:
                body = self._read_limited(response, MAX_ROBOTS_BYTES)
                parser = RobotFileParser(robots_url)
                parser.parse(body.decode(response.encoding or "utf-8", errors="replace").splitlines())
                result = (parser, "ok")
            else:
                result = (None, "blocked")
            response.close()
        except requests.RequestException:
            result = (None, "blocked")
        self._robots[origin] = result
        return result

    def _allowed_by_robots(self, url: str) -> bool:
        parser, status = self._get_robots(url)
        if status == "blocked":
            logger.info("Skipping %s because robots.txt could not be checked.", urlsplit(url).hostname)
            return False
        allowed = parser is None or parser.can_fetch(self.user_agent, url)
        if not allowed:
            logger.info("Skipping robots.txt-disallowed path on %s.", urlsplit(url).hostname)
        return allowed

    def _polite_delay(self, url: str) -> None:
        host = self._origin(url)
        with self._lock:
            now = time.monotonic()
            wait = self.delay_seconds - (now - self._last_request.get(host, 0.0))
            if wait > 0:
                self.sleeper(wait)
            self._last_request[host] = time.monotonic()

    @staticmethod
    def _read_limited(response: requests.Response, limit: int) -> bytes:
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_content(chunk_size=32_768):
            if not chunk:
                continue
            remaining = limit - size
            chunks.append(chunk[:remaining])
            size += min(len(chunk), remaining)
            if size >= limit:
                break
        return b"".join(chunks)

    def fetch(self, value: str) -> PageResult:
        try:
            current = normalize_url(value)
        except (ValueError, TypeError):
            return PageResult(str(value), "invalid_url", message="URL must be HTTP(S) without credentials.")

        for _ in range(MAX_REDIRECTS + 1):
            if not self._host_allowed(current):
                return PageResult(current, "blocked_host", message="URL is not a public, permitted HTTP(S) host.")
            if not self._allowed_by_robots(current):
                return PageResult(current, "blocked_robots", message="robots.txt disallows this URL or could not be checked.")

            self._polite_delay(current)
            try:
                response = self.session.get(
                    current,
                    headers={"User-Agent": self.user_agent, "Accept": "text/html,application/xhtml+xml,text/plain"},
                    timeout=self.timeout_seconds,
                    allow_redirects=False,
                    stream=True,
                )
            except requests.RequestException as error:
                logger.warning("Page request failed for %s (%s).", urlsplit(current).hostname, error.__class__.__name__)
                return PageResult(current, "request_failed", message=f"Request failed: {error.__class__.__name__}")

            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("Location")
                response.close()
                if not location:
                    return PageResult(current, "redirect_failed", message="Redirect did not include a destination.")
                current = urljoin(current, location)
                try:
                    current = normalize_url(current)
                except ValueError:
                    return PageResult(current, "redirect_failed", message="Redirect destination was not a valid HTTP(S) URL.")
                continue

            if response.status_code in {401, 403, 429}:
                response.close()
                logger.info("Stopping retrieval for %s after HTTP %s.", urlsplit(current).hostname, response.status_code)
                return PageResult(
                    current,
                    "access_limited",
                    response.status_code,
                    message=f"Site returned HTTP {response.status_code}; no attempt was made to bypass its restriction.",
                )
            if response.status_code < 200 or response.status_code >= 300:
                response.close()
                return PageResult(current, "http_error", response.status_code, message=f"Site returned HTTP {response.status_code}.")

            content_type = response.headers.get("Content-Type", "").lower()
            if "html" not in content_type and "text/plain" not in content_type:
                response.close()
                return PageResult(current, "unsupported_type", response.status_code, message="URL did not return HTML or plain text.")

            try:
                body = self._read_limited(response, MAX_RESPONSE_BYTES)
                encoding = response.encoding or "utf-8"
            except requests.RequestException:
                response.close()
                return PageResult(current, "read_failed", response.status_code, message="Could not read the response body.")
            finally:
                response.close()

            html = body.decode(encoding, errors="replace")
            lowered = html[:100_000].lower()
            if any(marker in lowered for marker in CHALLENGE_MARKERS):
                logger.info("Stopping retrieval for %s after detecting an access challenge.", urlsplit(current).hostname)
                return PageResult(current, "challenge", response.status_code, message="A challenge or anti-bot page was detected; retrieval stopped.")
            return PageResult(current, "ok", response.status_code, html=html)

        return PageResult(current, "redirect_limit", message="Redirect limit reached.")
