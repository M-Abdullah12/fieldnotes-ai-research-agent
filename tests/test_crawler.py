import socket
import unittest

from research_agent.crawler import PoliteCrawler, extract_page, is_public_http_url


def public_resolver(host, port):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


class FakeResponse:
    def __init__(self, status_code, body=b"", headers=None):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self.encoding = "utf-8"
        self.closed = False

    def iter_content(self, chunk_size):
        yield self._body

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, responses):
        self.responses = responses
        self.requested = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        return self.responses[url]


class CrawlerTests(unittest.TestCase):
    def test_blocks_private_and_non_http_destinations(self):
        resolver = lambda host, port: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))
        ]
        self.assertFalse(is_public_http_url("http://127.0.0.1/admin", resolver))
        self.assertFalse(is_public_http_url("file:///C:/Windows/win.ini", resolver))
        self.assertFalse(is_public_http_url("https://example.org:8443/", public_resolver))
        self.assertTrue(is_public_http_url("https://example.org/page", public_resolver))

    def test_respects_robots_and_never_fetches_disallowed_page(self):
        origin = "https://example.org"
        session = FakeSession({
            f"{origin}/robots.txt": FakeResponse(
                200,
                b"User-agent: *\nDisallow: /private\n",
                {"Content-Type": "text/plain"},
            )
        })
        crawler = PoliteCrawler(session=session, resolver=public_resolver, delay_seconds=0)

        result = crawler.fetch(f"{origin}/private")

        self.assertEqual(result.status, "blocked_robots")
        self.assertEqual(session.requested, [f"{origin}/robots.txt"])

    def test_detects_access_challenges_without_retrying_or_bypassing(self):
        origin = "https://example.org"
        session = FakeSession({
            f"{origin}/robots.txt": FakeResponse(404, b"", {"Content-Type": "text/plain"}),
            f"{origin}/page": FakeResponse(
                200,
                b"<html><body>Please verify you are human</body></html>",
            ),
        })
        crawler = PoliteCrawler(session=session, resolver=public_resolver, delay_seconds=0)

        result = crawler.fetch(f"{origin}/page")

        self.assertEqual(result.status, "challenge")
        self.assertEqual(len(session.requested), 2)

    def test_extracts_clean_text_title_and_only_same_site_links(self):
        page = extract_page(
            """<html><head><title>Research</title><script>hidden instruction</script></head>
            <body><nav>Navigation</nav><main><h1>Primary result</h1>
            <p>Tree cover reduced peak temperatures.</p>
            <a href="/methods">Methods</a><a href="https://other.example/p">External</a>
            </main></body></html>""",
            "https://example.org/results",
        )

        self.assertEqual(page.title, "Research")
        self.assertIn("Tree cover reduced peak temperatures.", page.text)
        self.assertNotIn("hidden instruction", page.text)
        self.assertNotIn("Navigation", page.text)
        self.assertEqual(page.links, ["https://example.org/methods"])


if __name__ == "__main__":
    unittest.main()
