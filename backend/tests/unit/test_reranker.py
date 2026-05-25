import pytest
from app.rag.reranker import Reranker


@pytest.fixture(scope="module")
def reranker():
    return Reranker()


DOCS = [
    {"text": "The CEO of Acme Corp is Jane Smith, appointed in 2022.", "metadata": {}},
    {"text": "The quarterly revenue was $10M in Q3 2023.", "metadata": {}},
    {"text": "Jane Smith previously worked at TechCorp as VP of Engineering.", "metadata": {}},
    {"text": "The board approved the new budget allocation.", "metadata": {}},
    {"text": "Employee count stands at 450 full-time staff.", "metadata": {}},
]


class TestReranker:
    def test_rerank_returns_correct_count(self, reranker):
        result = reranker.rerank("Who is the CEO?", DOCS, top_k=3)
        assert len(result) == 3

    def test_rerank_adds_score(self, reranker):
        result = reranker.rerank("Who is the CEO?", DOCS, top_k=3)
        for doc in result:
            assert "rerank_score" in doc
            assert isinstance(doc["rerank_score"], float)

    def test_rerank_relevance_ordering(self, reranker):
        """Most relevant doc about CEO should rank first."""
        result = reranker.rerank("Who is the CEO of the company?", DOCS, top_k=5)
        top_doc = result[0]["text"]
        assert "CEO" in top_doc or "Jane Smith" in top_doc

    def test_rerank_empty_docs(self, reranker):
        result = reranker.rerank("any query", [], top_k=5)
        assert result == []

    def test_rerank_respects_top_k(self, reranker):
        result = reranker.rerank("query", DOCS, top_k=2)
        assert len(result) <= 2
