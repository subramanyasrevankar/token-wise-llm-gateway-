"""Explainable request analysis: task categorization and complexity scoring."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Literal, Protocol

from app.providers.types import ChatMessage
from app.utils.token_utils import estimate_token_count

TaskCategory = Literal[
    "simple_qa",
    "summarization",
    "classification",
    "code_generation",
    "data_analysis",
    "reasoning",
    "creative_generation",
]


@dataclass(slots=True, frozen=True)
class RequestAnalysis:
    """Structured result of analyzing an incoming LLM request."""

    task_category: TaskCategory
    complexity_score: float
    input_tokens: int
    estimated_output_tokens: int
    signals: dict[str, float | int | str] = field(default_factory=dict)


class RequestAnalyzer(Protocol):
    """Protocol allowing heuristic analyzers to be swapped for ML classifiers later."""

    def analyze(self, messages: list[ChatMessage]) -> RequestAnalysis:
        ...


_CATEGORY_RULES: tuple[tuple[TaskCategory, tuple[str, ...], float, int], ...] = (
    (
        "code_generation",
        (
            "code",
            "python",
            "typescript",
            "javascript",
            "sql",
            "function",
            "class ",
            "refactor",
            "debug",
            "bug",
            "api",
            "regex",
            "algorithm",
            "implement",
            "```",
        ),
        0.55,
        400,
    ),
    (
        "data_analysis",
        (
            "analyze",
            "analysis",
            "dataset",
            "csv",
            "json",
            "metrics",
            "trend",
            "correlation",
            "statistics",
            "chart",
            "table",
            "aggregate",
        ),
        0.50,
        350,
    ),
    (
        "reasoning",
        (
            "why",
            "compare",
            "tradeoff",
            "trade-off",
            "architecture",
            "design",
            "prove",
            "step by step",
            "evaluate",
            "strategy",
            "root cause",
            "optimize",
        ),
        0.60,
        450,
    ),
    (
        "summarization",
        (
            "summarize",
            "summary",
            "tl;dr",
            "tldr",
            "condense",
            "key takeaways",
            "recap",
            "highlights",
        ),
        0.30,
        200,
    ),
    (
        "classification",
        (
            "classify",
            "categorize",
            "sentiment",
            "label",
            "tag ",
            "detect",
            "is this",
            "true or false",
            "yes or no",
        ),
        0.20,
        60,
    ),
    (
        "creative_generation",
        (
            "write a story",
            "poem",
            "essay",
            "blog",
            "marketing",
            "slogan",
            "brainstorm",
            "creative",
            "script",
            "draft an email",
        ),
        0.40,
        350,
    ),
)


class HeuristicRequestAnalyzer:
    """Explainable rule- and signal-based request analyzer."""

    def analyze(self, messages: list[ChatMessage]) -> RequestAnalysis:
        combined_text = "\n".join(m.content for m in messages).strip()
        lowered = combined_text.lower()
        input_tokens = estimate_token_count(combined_text)

        task_category: TaskCategory = "simple_qa"
        base_complexity = 0.20
        estimated_output_tokens = 150
        matched_keyword_hits = 0

        best_hits = 0
        for category, keywords, cat_base, default_out in _CATEGORY_RULES:
            hits = sum(
                1
                for kw in keywords
                if (kw in lowered if kw == "```" else re.search(rf"\b{re.escape(kw.strip())}\b", lowered) is not None)
            )
            if hits > best_hits:
                best_hits = hits
                task_category = category
                base_complexity = cat_base
                estimated_output_tokens = default_out
                matched_keyword_hits = hits

        # Token length contribution (up to +0.25)
        length_factor = min(input_tokens / 1200.0, 1.0) * 0.25

        # Multi-turn / system instruction depth (up to +0.10)
        turn_factor = min(max(len(messages) - 1, 0) / 5.0, 1.0) * 0.10

        # Structural complexity: code fences, numbered lists, multi-sentence constraints (up to +0.15)
        has_code_fence = "```" in combined_text
        sentence_count = len([s for s in re.split(r"[.!?;\n]+", combined_text) if s.strip()])
        structure_factor = (0.08 if has_code_fence else 0.0) + min(sentence_count / 10.0, 1.0) * 0.07

        raw_score = base_complexity + length_factor + turn_factor + structure_factor
        complexity_score = round(min(max(raw_score, 0.05), 1.0), 3)

        # Scale estimated output tokens modestly with input size
        if input_tokens > 300:
            estimated_output_tokens = min(int(estimated_output_tokens * 1.25), 2048)

        return RequestAnalysis(
            task_category=task_category,
            complexity_score=complexity_score,
            input_tokens=input_tokens,
            estimated_output_tokens=estimated_output_tokens,
            signals={
                "base_complexity": round(base_complexity, 3),
                "length_factor": round(length_factor, 3),
                "turn_factor": round(turn_factor, 3),
                "structure_factor": round(structure_factor, 3),
                "matched_keywords": matched_keyword_hits,
                "message_count": len(messages),
            },
        )
