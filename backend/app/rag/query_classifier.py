from __future__ import annotations

import re
from typing import Literal

import structlog

logger = structlog.get_logger(__name__)

# ── Conversational / chitchat patterns (checked first) ───────────────────────
CONVERSATIONAL_PATTERNS = [
    re.compile(r"^(hi|hello|hey|howdy|hiya|sup|yo)\b", re.I),
    re.compile(r"^(good (morning|afternoon|evening|day))\b", re.I),
    re.compile(r"^(how are you|how('s| is) it going|what'?s up|how do you do)\b", re.I),
    re.compile(r"^(thanks|thank you|thx|cheers|ty)\b", re.I),
    re.compile(r"^(bye|goodbye|see you|cya|later|take care)\b", re.I),
    re.compile(r"^(help|\?|what can you do|what do you do|who are you)\b", re.I),
    re.compile(r"^(ok|okay|got it|sounds good|great|nice|cool|awesome|perfect)\b", re.I),
]

# ── Canned replies keyed by intent ───────────────────────────────────────────
CONVERSATIONAL_REPLIES = {
    "greeting":      "Hello! How can I help you? Ask me anything about your uploaded documents.",
    "farewell":      "Goodbye! Come back whenever you need to search your documents.",
    "thanks":        "You're welcome! Let me know if you have more questions.",
    "help":          "I'm an AI assistant for your enterprise knowledge base. Upload documents and ask me questions — I'll find and summarise the relevant information for you.",
    "affirmation":   "Sure! Feel free to ask any questions about your documents.",
    "wellbeing":     "I'm doing great, thanks for asking! What would you like to know from your documents?",
    "default":       "Hi there! Ask me anything about your uploaded documents and I'll do my best to help.",
}

# ── Regex patterns for "simple extraction" queries ───────────────────────────
EXTRACTION_PATTERNS = [
    re.compile(r"^(what is|what are|who is|who are|when (is|was|did)|where (is|was))\b", re.I),
    re.compile(r"^(extract|find|list|show|give me|tell me)\b", re.I),
    re.compile(r"^(how many|how much|count|total)\b", re.I),
    re.compile(r"^(define|definition of|meaning of)\b", re.I),
    re.compile(r"(name|date|number|value|price|cost)\s*of\b", re.I),
]

# ── Regex patterns for "semantic reasoning" queries ──────────────────────────
REASONING_PATTERNS = [
    re.compile(r"^(why|how does|explain|describe|analyze|compare|contrast|evaluate)\b", re.I),
    re.compile(r"(reason|cause|effect|impact|implication|relationship|difference|similarity)\b", re.I),
    re.compile(r"(summarize|summary|overview|insight|recommendation|suggest)\b", re.I),
    re.compile(r"^(should|could|would|is it possible|what if|suppose)\b", re.I),
]

QueryType = Literal["conversational", "extraction", "reasoning"]


class QueryClassifier:
    """
    Classifies queries without calling the LLM.

    Decision tree:
    1. Check extraction patterns → return 'extraction'
    2. Check reasoning patterns → return 'reasoning'
    3. Length heuristic: short queries (<= 8 words) → 'extraction'
    4. Default → 'reasoning'

    When NOT to use LLM:
    - Factual lookups, entity extraction, date/number queries → regex/spaCy
    - Only complex reasoning, multi-hop, analytical queries warrant LLM calls
    """

    def classify(self, query: str) -> QueryType:
        query = query.strip()
        word_count = len(query.split())

        # Check conversational patterns first — bypass retrieval entirely
        for pattern in CONVERSATIONAL_PATTERNS:
            if pattern.search(query):
                logger.debug("query_classified", type="conversational", method="regex", query=query[:60])
                return "conversational"

        # Very short inputs (1–2 words) with no '?' are likely chitchat
        if word_count <= 2 and "?" not in query:
            logger.debug("query_classified", type="conversational", method="heuristic", query=query[:60])
            return "conversational"

        # Check extraction patterns (fast path)
        for pattern in EXTRACTION_PATTERNS:
            if pattern.search(query):
                logger.debug("query_classified", type="extraction", method="regex", query=query[:60])
                return "extraction"

        # Check reasoning patterns
        for pattern in REASONING_PATTERNS:
            if pattern.search(query):
                logger.debug("query_classified", type="reasoning", method="regex", query=query[:60])
                return "reasoning"

        # Length heuristic: short queries tend to be lookups
        if word_count <= 8 and "?" in query:
            logger.debug("query_classified", type="extraction", method="heuristic", query=query[:60])
            return "extraction"

        # Default to reasoning for complex / long queries
        logger.debug("query_classified", type="reasoning", method="default", query=query[:60])
        return "reasoning"

    def conversational_reply(self, query: str) -> str:
        """Return a canned reply for conversational messages."""
        q = query.lower().strip()
        if re.search(r"\b(bye|goodbye|see you|cya|later|take care)\b", q):
            return CONVERSATIONAL_REPLIES["farewell"]
        if re.search(r"\b(thanks|thank you|thx|cheers|ty)\b", q):
            return CONVERSATIONAL_REPLIES["thanks"]
        if re.search(r"\b(how are you|how('s| is) it going|what'?s up|how do you do)\b", q):
            return CONVERSATIONAL_REPLIES["wellbeing"]
        if re.search(r"\b(help|what can you do|what do you do|who are you)\b", q):
            return CONVERSATIONAL_REPLIES["help"]
        if re.search(r"\b(ok|okay|got it|sounds good|great|nice|cool|awesome|perfect)\b", q):
            return CONVERSATIONAL_REPLIES["affirmation"]
        if re.search(r"\b(hi|hello|hey|howdy|hiya|sup|yo|good (morning|afternoon|evening|day))\b", q):
            return CONVERSATIONAL_REPLIES["greeting"]
        return CONVERSATIONAL_REPLIES["default"]

    def should_use_llm(self, query_type: QueryType) -> bool:
        """
        Decision point: determines if LLM inference is warranted.

        Cost/latency optimisation:
        - 'extraction' type may be answerable directly from retrieved context
          without a full LLM pass, saving 5-30 seconds.
        - 'reasoning' always needs LLM for synthesis.
        """
        return query_type == "reasoning"
