import pytest
from app.rag.query_classifier import QueryClassifier


@pytest.fixture
def classifier():
    return QueryClassifier()


class TestQueryClassifier:
    def test_extraction_what_is(self, classifier):
        assert classifier.classify("What is the capital of France?") == "extraction"

    def test_extraction_find(self, classifier):
        assert classifier.classify("Find all mentions of the contract date") == "extraction"

    def test_extraction_list(self, classifier):
        assert classifier.classify("List all requirements in section 3") == "extraction"

    def test_extraction_how_many(self, classifier):
        assert classifier.classify("How many employees does the company have?") == "extraction"

    def test_reasoning_why(self, classifier):
        assert classifier.classify("Why did the project fail?") == "reasoning"

    def test_reasoning_explain(self, classifier):
        assert classifier.classify("Explain the differences between the two approaches") == "reasoning"

    def test_reasoning_analyze(self, classifier):
        assert classifier.classify("Analyze the impact of the policy change") == "reasoning"

    def test_reasoning_compare(self, classifier):
        assert classifier.classify("Compare and contrast the two strategies") == "reasoning"

    def test_should_use_llm_for_reasoning(self, classifier):
        assert classifier.should_use_llm("reasoning") is True

    def test_should_not_use_llm_for_extraction(self, classifier):
        assert classifier.should_use_llm("extraction") is False

    def test_short_query_heuristic(self, classifier):
        # Short question marks → extraction
        result = classifier.classify("Who is CEO?")
        assert result == "extraction"
