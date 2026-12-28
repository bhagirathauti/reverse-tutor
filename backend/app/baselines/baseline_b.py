"""Baseline B: Prompt-only AI beginner (role reversal, NO concept graph or reference judge)."""

from __future__ import annotations

import time

from app.baselines.baseline_a import BaselineRunResult
from app.sarvam_client import LLMClientProtocol
from app.schemas import LanguageCode, TopicPack


async def run_baseline_b(
    *,
    llm: LLMClientProtocol,
    topic: TopicPack,
    language: LanguageCode,
    teacher_turns: list[str],
) -> BaselineRunResult:
    """Run a pure prompt-only beginner agent with no structured graph or reference judge."""
    history: list[dict[str, str]] = [
        {
            "role": "system",
            "content": (
                f"You are a curious beginner learning about {topic.title} from a human teacher. "
                f"Respond in language '{language}'. "
                "Ask ONE natural follow-up question per turn without giving away answers."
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
            temperature=0.55,
            max_tokens=160,
            reasoning_effort=None,
        )
        latencies.append(int((time.perf_counter() - t0) * 1000))
        replies.append(reply)
        history.append({"role": "assistant", "content": reply})

    summary_prompt = (
        f"Now step out of character. Based ONLY on what the teacher said about {topic.title}, "
        "briefly list any strengths, misconceptions, contradictions, or missing concepts."
    )
    summary, _ = await llm.chat_text(
        messages=history + [{"role": "user", "content": summary_prompt}],
        temperature=0.1,
        max_tokens=256,
        reasoning_effort=None,
    )

    return BaselineRunResult(
        system_name="Baseline B (Prompt-Only Beginner)",
        replies=replies,
        flagged_misconception_nodes=[],
        assessed_nodes=[],
        detected_contradiction=False,
        summary=summary,
        mean_turn_latency_ms=int(sum(latencies) / max(len(latencies), 1)),
    )
