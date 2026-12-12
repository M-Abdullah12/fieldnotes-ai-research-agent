import unittest

from research_agent.evidence import SourceRegistry, normalize_url, rank_sources


class EvidenceTests(unittest.TestCase):
    def test_registry_deduplicates_urls_and_retains_retrieval_metadata(self):
        registry = SourceRegistry()
        first = registry.register(
            "https://example.org/article#section",
            "Research article",
            "Tree canopy reduced heat exposure in the observed neighborhood.",
            "tree canopy heat exposure",
        )
        duplicate = registry.register(
            "https://example.org/article",
            "A later title",
            "A longer verified report about tree canopy and heat exposure.",
            "tree canopy heat exposure",
        )

        self.assertIs(first, duplicate)
        self.assertEqual(len(registry.all()), 1)
        self.assertEqual(first.id, "S1")
        self.assertTrue(first.retrieved_at)
        self.assertTrue(first.evidence_excerpt)
        self.assertEqual(normalize_url(first.url), "https://example.org/article")

    def test_local_relevance_ranks_the_most_supported_source_first(self):
        registry = SourceRegistry()
        relevant = registry.register(
            "https://example.org/trees",
            "Urban tree canopy and heat",
            "Tree canopy shades streets and lowers local heat exposure during summer.",
            "urban tree heat",
        )
        registry.register(
            "https://example.org/other",
            "Ocean currents",
            "Ocean circulation influences marine climate and biodiversity.",
            "urban tree heat",
        )

        ranked = rank_sources("urban tree canopy heat", registry.all())

        self.assertEqual(ranked[0][1].id, relevant.id)


if __name__ == "__main__":
    unittest.main()
