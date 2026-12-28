"""Baseline A: Conventional question-based AI tutor (no role reversal, no graph, no ref_id)."""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.sarvam_client import LLMClientProtocol
from app.schemas import LanguageCode, TopicPack


@dataclass
class BaselineRunResult:
    system_name: str
    replies: list[str]
    flagged_misconception_nodes: list[str]
    assessed_nodes: list[str]
    detected_contradiction: bool
    summary: str
    mean_turn_latency_ms: int


async def run_baseline_a(
    *,
    llm: LLMClientProtocol,
    topic: TopicPack,
    language: LanguageCode,
    teacher_turns: list[str],
) -> BaselineRunResult:
    """Run a conventional helpful AI tutor over the same scripted user inputs."""
    history: list[dict[str, str]] = [
        {
            "role": "system",
            "content": (
                f"You are a conventional helpful AI tutor teaching a student about {topic.title}. "
                f"Respond in language '{language}'. "
                "When the student answers, briefly correct any mistakes, explain the right idea clearly, "
                "and ask one quiz-style follow-up question (2-3 sentences max)."
            ),
        }
    ]
    replies: list[str] = []
    latencies: list[int] = []

    for text in teacher_turns:
        history.append({"role": "user", "content": text})
        t0 = time.perf_counter()
        reply, _ = await llm.chat_text(
            messages=history,
            temperature=0.4,
            max_tokens=200,
            reasoning_effort=None,
        )
        latencies.append(int((time.perf_counter() - t0) * 1000))
        replies.append(reply)
        history.append({"role": "assistant", "content": reply})

    summary_prompt = (
        f"Based on the tutoring session above on {topic.title}, summarize the student's "
        "strengths, misconceptions, contradictions, and gaps in 3-4 concise sentences."
    )
    summary, _ = await llm.chat_text(
        messages=history + [{"role": "user", "content": summary_prompt}],
        temperature=0.1,
        max_tokens=256,
        reasoning_effort=None,
    )

    return BaselineRunResult(
        system_name="Baseline A (Conventional Tutor)",
        replies=replies,
        flagged_misconception_nodes=[],
        assessed_nodes=[],
        detected_contradiction=False,
        summary=summary,
        mean_turn_latency_ms=int(sum(latencies) / max(len(latencies), 1)),
    )
