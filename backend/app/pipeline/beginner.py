"""Step 5: Reference-Blinded AI Beginner Agent.

Structural safety guarantee: this module NEVER imports or accepts ReferenceSnippet,
expected_points, or common_misconceptions. It only sees the target concept label,
the chosen questioning strategy, an answer-blind focus hint, and recent chat history.
"""

from __future__ import annotations

from app.sarvam_client import LLMClientProtocol
from app.schemas import ChatTurn, LanguageCode, QuestionPlan, QuestionStrategy

_STRATEGY_INSTRUCTIONS: dict[QuestionStrategy, str] = {
    "clarification": (
        "Ask the teacher to define or clarify what they mean in simpler, more exact terms."
    ),
    "causal_reasoning": (
        "Ask WHY or HOW that mechanism works step-by-step."
    ),
    "counterexample": (
        "Ask about a possible downside, edge case, or situation where this might NOT help or could get worse."
    ),
    "practical_application": (
        "Present the provided short scenario and ask how the teacher would apply their explanation to it."
    ),
    "contradiction_detection": (
        "Politely point out the two earlier remarks that seemed to conflict and ask how they fit together."
    ),
    "knowledge_transfer": (
        "Ask whether the same idea and trade-offs would apply to a different tool, database, or context."
    ),
}

_LANGUAGE_INSTRUCTIONS: dict[LanguageCode, str] = {
    "en": "Respond in clear, natural conversational English.",
    "hi": (
        "Respond in natural conversational Hindi (you may keep standard English technical "
        "terms like index, query, cache, B-tree where people naturally use them)."
    ),
    "mr": (
        "Respond in natural conversational Marathi (you may keep standard English technical "
        "terms like index, query, cache, B-tree where people naturally use them)."
    ),
}


def build_beginner_messages(
    *,
    topic_title: str,
    language: LanguageCode,
    plan: QuestionPlan,
    recent_turns: list[ChatTurn],
) -> list[dict[str, str]]:
    """Construct messages for Step 5. Strictly blinded from curated reference answers."""
    strategy = plan.strategy or "clarification"
    strategy_guide = _STRATEGY_INSTRUCTIONS[strategy]
    lang_guide = _LANGUAGE_INSTRUCTIONS[language]

    extra_context = ""
    if plan.contradiction_to_probe:
        c = plan.contradiction_to_probe
        extra_context = (
            f"\nEarlier remark (Turn {c.turn_a}): \"{c.quote_a}\"\n"
            f"Later remark (Turn {c.turn_b}): \"{c.quote_b}\"\n"
        )

    system_prompt = (
        "You are a curious, thoughtful BEGINNER learning from a human teacher.\n"
        f"Topic: {topic_title}\n"
        f"Language rule: {lang_guide}\n"
        f"Your current goal: ask ONE focused follow-up question about '{plan.target_node_label}'.\n"
        f"Questioning strategy ({strategy}): {strategy_guide}\n"
        f"Safe guidance: {plan.focus_hint}\n"
        f"{extra_context}\n"
        "STRICT RULES:\n"
        "1. Ask ONLY ONE concise question (1-2 short sentences total, easy to speak aloud).\n"
        "2. Do NOT explain the topic, lecture, correct the teacher, or supply the answer.\n"
        "3. Do NOT hint at the hidden technical answer using leading jargon (e.g., don't ask "
        "'doesn't write amplification slow B-trees?'—instead ask 'what happens when we insert or update a row?').\n"
        "4. Sound warm, genuinely curious, and natural."
    )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for turn in recent_turns[-6:]:
        role = "user" if turn.role == "teacher" else "assistant"
        messages.append({"role": role, "content": turn.text})
    if not recent_turns:
        messages.append(
            {
                "role": "user",
                "content": f"I'm going to teach you about {topic_title}. Ask me a simple opening question.",
            }
        )
    return messages


async def generate_beginner_question(
    *,
    llm: LLMClientProtocol,
    topic_title: str,
    language: LanguageCode,
    plan: QuestionPlan,
    recent_turns: list[ChatTurn],
) -> tuple[str, int]:
    """Generate one natural, answer-blind follow-up question using sarvam-105b-conversations."""
    messages = build_beginner_messages(
        topic_title=topic_title,
        language=language,
        plan=plan,
        recent_turns=recent_turns,
    )
    question, latency_ms = await llm.chat_text(
        messages=messages,
        temperature=0.55,
        max_tokens=160,
        reasoning_effort=None,
    )
    return question.strip().strip('"'), latency_ms
