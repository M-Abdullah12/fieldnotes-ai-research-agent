import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import research_agent.app as app_module


class StubAgent:
    def run(self, question, seed_urls, on_progress):
        on_progress({"stage": "searching", "query": "generated query"})
        on_progress({
            "stage": "reviewing",
            "source": {
                "id": "S1",
                "title": "Source title",
                "domain": "example.org",
                "url": "https://example.org/source",
            },
        })
        return {
            "answer": "Evidence-backed answer [S1].",
            "sources": [{
                "id": "S1",
                "title": "Source title",
                "domain": "example.org",
                "url": "https://example.org/source",
                "evidence_excerpt": "Verified source passage.",
                "retrieved_at": "2026-01-01T00:00:00+00:00",
            }],
            "limitations": [],
        }


class AppTests(unittest.TestCase):
    def test_ui_and_research_events_are_served(self):
        with patch.object(app_module, "ResearchAgent", StubAgent):
            client = TestClient(app_module.app)
            page = client.get("/")
            response = client.post(
                "/api/research",
                json={
                    "question": "Test question",
                    "seed_urls": ["https://example.org/"],
                },
            )

        self.assertEqual(page.status_code, 200)
        self.assertIn("seed-urls", page.text)
        self.assertEqual(response.status_code, 200)
        events = [
            json.loads(line[6:])
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        self.assertEqual([event["type"] for event in events], ["progress", "progress", "result"])
        self.assertEqual(events[0]["query"], "generated query")
        self.assertEqual(events[-1]["sources"][0]["url"], "https://example.org/source")


if __name__ == "__main__":
    unittest.main()
