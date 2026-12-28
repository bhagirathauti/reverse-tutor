"""Step 3A: Evidence-grounded Knowledge Judge.

Checks each extracted claim strictly against curated reference snippets and prior
session claims (to detect internal contradictions). Strips any invalid ref_id and
downgrades ungrounded verdicts to `uncertain` so the system never invents scores.
"""

from __future__ import annotations

import json

from app.sarvam_client import LLMClientProtocol
from app.schemas import (
    ClaimVerdict,
    ExtractedClaim,
    JudgmentResult,
    SessionState,
    TopicPack,
)

_SYSTEM_PROMPT = """You are the strict Evidence-Grounded Knowledge Judge of ReverseTutor.
Evaluate each extracted teacher claim ONLY against the provided curated reference snippets and the teacher's prior claims in this session.

Allowed verdict values (check `contradicted` FIRST whenever `prior_teacher_claims` is non-empty):
- "contradicted": Directly conflicts with an earlier claim made by the SAME teacher in `prior_teacher_claims` (even if the new claim is also factually wrong against references). Populate `contradicts_claim_id` and `contradicts_quote`.
- "misconception": Factually incorrect or conflicts with a provided reference snippet (when it does not contradict an earlier turn by the same teacher).
- "supported": Clearly accurate and supported by one or more provided ref_ids.
- "partial": True directionally, but omits an important nuance/trade-off from expected_points.
- "uncertain": The provided references do not sufficiently verify or refute the claim, OR the claim is too vague to judge reliably. Do NOT guess.

Rules:
1. Cite ONLY exact `ref_id` values present in `references`. Whenever marking `supported`, `partial`, or `misconception`, ALWAYS populate `ref_ids` with the reference snippet(s) that verify or refute the claim.
2. Preserve `user_quote` verbatim from the claim's `original_quote`.
3. Keep `rationale` concise (1-2 sentences), factual, and grounded in the cited reference.
4. Populate `covered_points` and `missing_points` using concise phrases aligned with `expected_points` of the mapped concept node.
5. Choose the BEST matching `node_id` from `concepts` for each claim (you may correct a claim's initial `target_node_ids` if another node matches the claim better, e.g., write/update claims belong to `write_tradeoff`). Produce one verdict per (claim, relevant node_id). If one claim mixes two concepts, emit one verdict per concept."""


async def judge_claims(
    *,
    llm: LLMClientProtocol,
    topic: TopicPack,
    session: SessionState,
    claims: list[ExtractedClaim],
) -> tuple[JudgmentResult, int]:
    """Verify extracted claims against curated references and prior session claims."""
    if not claims:
        return JudgmentResult(verdicts=[]), 0

    concept_map = topic.get_concept_map()
    ref_map = topic.get_reference_map()

    # Collect prior teacher claims for contradiction checking
    prior_claims: list[dict[str, str | int]] = []
    for node_state in session.nodes.values():
        for entry in node_state.evidence:
            prior_claims.append(
                {
                    "claim_id": entry.claim_id,
                    "turn_number": entry.turn_number,
                    "node_id": entry.node_id,
                    "user_quote": entry.user_quote,
                    "canonical_text": entry.canonical_text,
                    "verdict": entry.verdict,
                }
            )

    # Curated topic packs are compact (~6-10 nodes/refs), so pass the full set
    # to prevent misrouting when an extracted claim (especially a misconception)
    # initially had an imperfect or empty target_node_ids list.
    relevant_concepts = [
        {
            "node_id": c.node_id,
            "label": c.label,
            "expected_points": c.expected_points,
            "common_misconceptions": c.common_misconceptions,
            "ref_ids": c.ref_ids,
        }
        for c in topic.concepts
    ]
    relevant_refs = [
        {
            "ref_id": r.ref_id,
            "title": r.title,
            "text": r.text,
        }
        for r in topic.references
    ]

    user_prompt = json.dumps(
        {
            "topic": topic.title,
            "extracted_claims": [c.model_dump() for c in claims],
            "prior_teacher_claims": prior_claims,
            "concepts": relevant_concepts,
            "references": relevant_refs,
        },
        ensure_ascii=False,
        indent=2,
    )

    result, latency_ms = await llm.chat_json(
        system_prompt=_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=JudgmentResult,
        temperature=0.0,
        max_tokens=1800,
        reasoning_effort="medium",
    )

    valid_ref_ids = set(ref_map.keys())
    valid_node_ids = set(concept_map.keys())
    claim_lookup = {c.claim_id: c for c in claims}
    sanitized: list[ClaimVerdict] = []

    for verdict in result.verdicts:
        if verdict.node_id not in valid_node_ids:
            continue
        src_claim = claim_lookup.get(verdict.claim_id)
        if not verdict.user_quote.strip() and src_claim:
            verdict.user_quote = src_claim.original_quote
        if not verdict.canonical_text.strip() and src_claim:
            verdict.canonical_text = src_claim.canonical_text
        if not verdict.rationale.strip():
            verdict.rationale = "Evaluated against curated reference snippets."
        # Strip hallucinated ref_ids
        verdict.ref_ids = [rid for rid in verdict.ref_ids if rid in valid_ref_ids]
        # Integrity guardrail: never allow unsupported grounded verdict without a ref_id
        if verdict.verdict in ("supported", "partial", "misconception") and not verdict.ref_ids:
            verdict.verdict = "uncertain"
            verdict.rationale = (
                f"Uncertain — no valid curated reference matched. ({verdict.rationale})"
            )
        sanitized.append(verdict)

    return JudgmentResult(verdicts=sanitized), latency_ms
