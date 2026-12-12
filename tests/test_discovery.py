import socket
import unittest

from research_agent.crawler import PageResult
from research_agent.discovery import CustomDiscovery, reconstruct_abstract
from research_agent.evidence import SourceRegistry


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {
            "results": [{
                "title": "Urban canopy and heat exposure",
                "doi": "https://doi.org/10.0000/example",
                "publication_date": "2025-01-01",
                "abstract_inverted_index": {
                    "Urban": [0],
                    "canopy": [1],
                    "reduces": [2],
                    "heat": [3],
                    "exposure.": [4],
                },
                "primary_location": {
                    "landing_page_url": "https://paper.example.org/urban-canopy"
                },
            }]
        }


class FakeSession:
    def get(self, *args, **kwargs):
        return FakeResponse()


class FakeCrawler:
    resolver = staticmethod(
        lambda host, port: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
        ]
    )

    def fetch(self, url):
        return PageResult(
            url=url,
            status="ok",
            html="<html><title>Urban canopy study</title><body><p>Urban canopy reduced summer heat exposure.</p></body></html>",
        )


class DiscoveryTests(unittest.TestCase):
    def test_reconstructs_dataset_abstract_in_word_order(self):
        self.assertEqual(
            reconstruct_abstract({"reduces": [2], "Urban": [0], "heat": [3], "canopy": [1]}),
            "Urban canopy reduces heat",
        )

    def test_openalex_dataset_and_crawler_populate_traceable_registry(self):
        crawler = FakeCrawler()
        discovery = CustomDiscovery(crawler=crawler, session=FakeSession())
        registry = SourceRegistry()
        events = []

        result = discovery.search("urban canopy heat", [], registry, events.append)

        self.assertEqual(len(result["sources"]), 1)
        source = registry.all()[0]
        self.assertEqual(source.url, "https://paper.example.org/urban-canopy")
        self.assertEqual(source.metadata_source, "Fetched webpage")
        self.assertIn("summer heat exposure", source.text)
        self.assertTrue(source.retrieved_at)
        self.assertTrue(any(event.get("query") for event in events))


if __name__ == "__main__":
    unittest.main()
