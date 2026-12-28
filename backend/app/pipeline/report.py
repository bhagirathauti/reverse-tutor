"""Step 6: Evidence-grounded End-of-Session Assessment Report."""

from __future__ import annotations

import json

from pydantic import BaseModel

from app.pipeline.graph import coverage_summary
from app.sarvam_client import LLMClientProtocol
from app.schemas import (
    EvidenceEntry,
    FinalReport,
    ReportItem,
    SessionState,
    TopicPack,
)


class _ReportSynthesis(BaseModel):
    overview: str
    recommended_revision: list[str]


_SYSTEM_PROMPT = """You are writing the concise executive summary of a ReverseTutor assessment report.
Ground EVERY claim strictly in the provided evidence counts, node statuses, and teacher quotes.
Rules:
1. Do NOT invent numeric mastery scores or percentages.
2. Keep `overview` to 2-3 clear sentences: what was well established, what needs follow-up/correction, and any unresolved contradiction or uncertainty.
3. Provide 2-4 concrete, actionable bullets in `recommended_revision` tied to weak/misunderstood/unexplored nodes."""


def _build_report_items(
    session: SessionState,
    topic: TopicPack,
) -> tuple[
    list[ReportItem],
    list[ReportItem],
    list[ReportItem],
    list[ReportItem],
    list[EvidenceEntry],
]:
    strengths: list[ReportItem] = []
    partial_or_gaps: list[ReportItem] = []
    misconceptions: list[ReportItem] = []
    uncertain_claims: list[ReportItem] = []
    evidence_trail: list[EvidenceEntry] = []

    concept_map = topic.get_concept_map()

    for node in topic.concepts:
        ns = session.nodes[node.node_id]
        evidence_trail.extend(ns.evidence)

        quotes = [e.user_quote for e in ns.evidence]
        ref_ids: list[str] = []
        for e in ns.evidence:
            for rid in e.ref_ids:
                if rid not in ref_ids:
                    ref_ids.append(rid)
        if not ref_ids:
            ref_ids = list(concept_map[node.node_id].ref_ids)

        latest_rationale = ns.evidence[-1].rationale if ns.evidence else "Not yet explained."

        if ns.status == "supported":
            strengths.append(
                ReportItem(
                    node_id=ns.node_id,
                    label=ns.label,
                    verdict="supported",
                    summary=latest_rationale,
                    user_quotes=quotes,
                    ref_ids=ref_ids,
                )
            )
        elif ns.status == "misconception":
            misconceptions.append(
                ReportItem(
                    node_id=ns.node_id,
                    label=ns.label,
                    verdict="misconception",
                    summary=latest_rationale,
                    user_quotes=quotes,
                    ref_ids=ref_ids,
                    recommended_action=f"Review {', '.join(ref_ids)} and re-explain '{ns.label}'.",
                )
            )
        elif ns.status == "uncertain":
            uncertain_claims.append(
                ReportItem(
                    node_id=ns.node_id,
                    label=ns.label,
                    verdict="uncertain",
                    summary=latest_rationale,
                    user_quotes=quotes,
                    ref_ids=ref_ids,
                    recommended_action="Clarify this claim with concrete detail tied to the reference.",
                )
            )
        elif ns.status in ("partial", "unexplored"):
            missing_text = (
                f" Missing: {', '.join(ns.missing_points[:2])}."
                if ns.missing_points
                else ""
            )
            summary = (
                f"Not covered during this session.{missing_text}"
                if ns.status == "unexplored"
                else f"{latest_rationale}{missing_text}"
            )
            partial_or_gaps.append(
                ReportItem(
                    node_id=ns.node_id,
                    label=ns.label,
                    verdict="partial",
                    summary=summary.strip(),
                    user_quotes=quotes,
                    ref_ids=ref_ids,
                    recommended_action=f"Revisit '{ns.label}' (refs: {', '.join(ref_ids)}).",
                )
            )

    evidence_trail.sort(key=lambda e: (e.turn_number, e.claim_id))
    return strengths, partial_or_gaps, misconceptions, uncertain_claims, evidence_trail


async def generate_final_report(
    *,
    llm: LLMClientProtocol | None,
    session: SessionState,
    topic: TopicPack,
) -> tuple[FinalReport, int]:
    """Generate a fully evidence-grounded FinalReport (works even if LLM synthesis fails)."""
    strengths, partial_or_gaps, misconceptions, uncertain_claims, trail = (
        _build_report_items(session, topic)
    )
    summary_counts = coverage_summary(session)

    # Deterministic fallback narrative so report always succeeds & stays grounded
    overview = (
        f"Across {session.turn_count} teaching turn(s) on {topic.title}, "
        f"{summary_counts['supported']} concept(s) were well supported, "
        f"{summary_counts['partial']} partially covered, "
        f"{summary_counts['misconception']} flagged as misconceptions, "
        f"{len(session.contradictions)} contradiction(s) recorded, and "
        f"{summary_counts['unexplored']} concept(s) left unexplored."
    )
    recommended_revision = [
        item.recommended_action or f"Review {item.label}."
        for item in (misconceptions + uncertain_claims + partial_or_gaps)[:4]
    ]
    if not recommended_revision:
        recommended_revision = [
            f"Try applying {topic.title} to a new real-world scenario or explaining it in another language."
        ]

    latency_ms = 0
    if llm is not None and trail:
        try:
            payload = {
                "topic": topic.title,
                "coverage_counts": summary_counts,
                "strengths": [s.label for s in strengths],
                "partial_or_gaps": [
                    {"label": g.label, "summary": g.summary} for g in partial_or_gaps
                ],
                "misconceptions": [
                    {"label": m.label, "quotes": m.user_quotes, "summary": m.summary}
                    for m in misconceptions
                ],
                "contradictions": [
                    {
                        "quote_a": c.quote_a,
                        "quote_b": c.quote_b,
                        "resolved": c.resolved,
                    }
                    for c in session.contradictions
                ],
                "uncertain": [u.label for u in uncertain_claims],
            }
            synthesis, latency_ms = await llm.chat_json(
                system_prompt=_SYSTEM_PROMPT,
                user_prompt=json.dumps(payload, ensure_ascii=False, indent=2),
                response_model=_ReportSynthesis,
                temperature=0.2,
                max_tokens=512,
                reasoning_effort="low",
            )
            if synthesis.overview and len(synthesis.overview.strip()) >= 20:
                overview = synthesis.overview.strip()
            if synthesis.recommended_revision:
                recommended_revision = [
                    r.strip() for r in synthesis.recommended_revision if r.strip()
                ][:4] or recommended_revision
        except Exception:
            # Keep deterministic grounded fallback on LLM failure
            pass

    report = FinalReport(
        session_id=session.session_id,
        topic_id=topic.topic_id,
        topic_title=topic.title,
        language=session.language,
        overview=overview,
        strengths=strengths,
        partial_or_gaps=partial_or_gaps,
        misconceptions=misconceptions,
        contradictions=session.contradictions,
        uncertain_claims=uncertain_claims,
        recommended_revision=recommended_revision,
        coverage_summary=summary_counts,
        evidence_trail=trail,
    )
    return report, latency_ms
