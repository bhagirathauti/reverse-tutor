"""Step 2: Extract atomic factual claims and concept mappings from a teacher turn."""

from __future__ import annotations

import json

from app.sarvam_client import LLMClientProtocol
from app.schemas import ExtractionResult, LanguageCode, TopicPack

_SYSTEM_PROMPT = """You are the Claim Extraction stage of ReverseTutor.
Given a human teacher's explanation (which may be in English, Hindi, Marathi, or code-mixed Hinglish/Marathi-English), extract atomic, checkable factual claims.

Rules:
1. Split compound explanations into SEPARATE atomic claims (e.g., sentences joined by "and", "but", "because", "while", or commas). Never bundle two distinct facts into one claim.
2. Keep `original_quote` EXACTLY verbatim as the specific phrase/clause written by the teacher for that claim (never translate or rewrite `original_quote`).
3. Write `canonical_text` in crisp, neutral English so claims can be checked reliably against English reference notes.
4. Map EVERY factual claim—INCLUDING misconceptions, false statements, or contradictions—to the most relevant `node_id`(s) from `concept_nodes`. Only leave `target_node_ids` empty if the claim is completely unrelated to the topic.
5. Assign sequential IDs like `t{turn}_c1`, `t{turn}_c2`, etc.
6. Do NOT judge whether a claim is right or wrong yet—extract neutrally.
7. Conversational replies that start with "Because...", "Since...", "Yes, ...", or "So..." ARE factual claims when paired with `previous_beginner_question`—extract every assertion inside them.
8. Only return an empty `claims` list if the teacher truly makes zero factual assertions (e.g., "I don't know", "can you repeat?", or a greeting).

Example output shape:
{"claims": [{"claim_id": "t1_c1", "canonical_text": "Indexes speed up reads by avoiding full table scans.", "original_quote": "Indexes speed up reads without scanning the whole table", "target_node_ids": ["core_purpose"], "language_detected": "en"}], "off_topic_note": null}"""


async def extract_claims(
    *,
    llm: LLMClientProtocol,
    topic: TopicPack,
    teacher_text: str,
    turn_number: int,
    language: LanguageCode,
    last_beginner_question: str | None = None,
) -> tuple[ExtractionResult, int]:
    """Extract structured claims from one teacher turn."""
    concept_catalog = [
        {
            "node_id": c.node_id,
            "label": c.label,
            "short_description": c.short_description,
        }
        for c in topic.concepts
    ]
    valid_node_ids = {c.node_id for c in topic.concepts}

    user_prompt = json.dumps(
        {
            "topic": topic.title,
            "turn_number": turn_number,
            "selected_language": language,
            "previous_beginner_question": last_beginner_question or "",
            "teacher_explanation": teacher_text,
            "concept_nodes": concept_catalog,
        },
        ensure_ascii=False,
        indent=2,
    )

    result, latency_ms = await llm.chat_json(
        system_prompt=_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=ExtractionResult,
        temperature=0.0,
        max_tokens=2048,
        reasoning_effort="medium",
    )

    # Guard against occasional premature empty extraction on substantive teacher turns
    lower_text = teacher_text.strip().lower()
    is_non_answer = lower_text in {
        "i don't know",
        "idk",
        "not sure",
        "no idea",
        "skip",
        "next",
        "hi",
        "hello",
    }
    if not result.claims and not is_non_answer and len(teacher_text.split()) >= 4:
        retry_result, retry_ms = await llm.chat_json(
            system_prompt=_SYSTEM_PROMPT,
            user_prompt=(
                f"{user_prompt}\n\n"
                "NOTE: Read `teacher_explanation` in context of `previous_beginner_question`. "
                "Even if it starts with 'Because' or 'Since', it contains factual assertion(s). "
                "Extract each atomic claim now (including any incorrect claims)."
            ),
            response_model=ExtractionResult,
            temperature=0.0,
            max_tokens=2048,
            reasoning_effort="medium",
        )
        if retry_result.claims:
            result = retry_result
        latency_ms += retry_ms

    # Sanitize claim IDs, quotes, and node IDs deterministically
    cleaned_claims = []
    for idx, claim in enumerate(result.claims, start=1):
        claim.canonical_text = claim.canonical_text.strip()
        claim.original_quote = claim.original_quote.strip()
        # Backfill missing quote/canonical text so a minor LLM omission never 502s a turn
        if not claim.original_quote:
            claim.original_quote = claim.canonical_text or teacher_text.strip()
        if not claim.canonical_text:
            claim.canonical_text = claim.original_quote
        if not claim.original_quote:
            continue
        if not claim.claim_id or not claim.claim_id.startswith(f"t{turn_number}_"):
            claim.claim_id = f"t{turn_number}_c{idx}"
        claim.target_node_ids = [
            nid for nid in claim.target_node_ids if nid in valid_node_ids
        ]
        cleaned_claims.append(claim)
    result.claims = cleaned_claims

    return result, latency_ms
