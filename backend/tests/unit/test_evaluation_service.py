import pytest
from app.services.evaluation_service import EvaluationService


@pytest.fixture
def eval_service():
    return EvaluationService()


class TestEvaluationService:
    def test_faithfulness_high_for_grounded_answer(self, eval_service):
        answer = "The contract was signed on January 15, 2024 by CEO Jane Smith."
        docs = [{"text": "The contract was signed on January 15, 2024 by CEO Jane Smith, representing Acme Corp."}]
        score = eval_service._compute_faithfulness(answer, docs)
        assert score > 0.7

    def test_faithfulness_low_for_ungrounded_answer(self, eval_service):
        answer = "The contract was signed in Australia by someone named Bob."
        docs = [{"text": "The quarterly report shows strong revenue growth in Q3."}]
        score = eval_service._compute_faithfulness(answer, docs)
        assert score < 0.3

    def test_faithfulness_empty_docs_returns_zero(self, eval_service):
        score = eval_service._compute_faithfulness("some answer", [])
        assert score == 0.0

    def test_hallucination_detected_low_faithfulness(self, eval_service):
        answer = "Bob Marley invented the computer in 1776."
        docs = [{"text": "Charles Babbage designed an early mechanical computer in the 19th century."}]
        result = eval_service._detect_hallucination(answer, docs, faithfulness_score=0.1)
        assert result is True

    def test_no_hallucination_high_faithfulness(self, eval_service):
        answer = "Revenue was $10 million."
        docs = [{"text": "The company reported revenue of $10 million for the fiscal year."}]
        result = eval_service._detect_hallucination(answer, docs, faithfulness_score=0.9)
        assert result is False

    @pytest.mark.asyncio
    async def test_full_evaluation(self, eval_service):
        query = "What is the revenue?"
        answer = "The revenue is $10 million."
        docs = [{"text": "Company revenue is $10 million this year.", "metadata": {}}]
        result = await eval_service.evaluate(query, answer, docs)
        assert "faithfulness_score" in result
        assert "retrieval_precision" in result
        assert "hallucination_detected" in result
        assert 0.0 <= result["faithfulness_score"] <= 1.0
