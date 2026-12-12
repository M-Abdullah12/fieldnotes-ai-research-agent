import json
import unittest
from types import SimpleNamespace

from research_agent.agent import ResearchAgent
from research_agent.evidence import SourceRegistry


class FakeCompletions:
    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        message = self.answers.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeClient:
    def __init__(self, answers):
        self.completions = FakeCompletions(answers)
        self.chat = SimpleNamespace(completions=self.completions)


class FakeDiscovery:
    class Crawler:
        def fetch(self, url):
            raise AssertionError("This test does not fetch arbitrary URLs.")

    crawler = Crawler()

    def search(self, query, seeds, registry, on_progress):
        source = registry.register(
            "https://research.example.org/evidence",
            "Verified research",
            f"Independent evidence about {query} supports the reported finding.",
            query,
        )
        on_progress({"stage": "evidence", "source": source.public_dict()})
        return {"query": query, "sources": [source.public_dict()], "warnings": []}


def tool_call(name, arguments, call_id="call-1"):
    return {
        "role": "assistant",
        "tool_calls": [{
            "id": call_id,
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }],
    }


class AgentTests(unittest.TestCase):
    def test_runs_multiple_tool_decisions_and_cites_retrieved_evidence(self):
        client = FakeClient([
            tool_call("search_web", {"query": "first targeted query"}),
            tool_call("search_within_sources", {"query": "verify the finding"}, "call-2"),
            {"role": "assistant", "content": "The retrieved evidence supports the finding [S1]."},
        ])
        agent = ResearchAgent(
            client=client,
            discovery=FakeDiscovery(),
            registry=SourceRegistry(),
            model="test-model",
        )
        events = []

        result = agent.run("A research question", on_progress=events.append)

        self.assertEqual(len(client.completions.requests), 3)
        self.assertEqual(result["sources"][0]["id"], "S1")
        self.assertIn("[S1]", result["answer"])
        self.assertTrue(any(event.get("query") == "first targeted query" for event in events))

    def test_rejects_unknown_citation_ids_and_requests_a_revision(self):
        client = FakeClient([
            tool_call("search_web", {"query": "evidence"}),
            {"role": "assistant", "content": "Unsupported claim [S9]."},
            {"role": "assistant", "content": "The evidence supports this conclusion [S1]."},
        ])
        agent = ResearchAgent(client=client, discovery=FakeDiscovery(), registry=SourceRegistry())

        result = agent.run("Another question")

        self.assertEqual(len(client.completions.requests), 3)
        self.assertIn("[S1]", result["answer"])


if __name__ == "__main__":
    unittest.main()
