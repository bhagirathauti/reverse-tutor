"""Step 3B: Deterministic Session Knowledge Graph updater.

Maintains node statuses, covered/missing points, immutable evidence entries,
and explicit contradiction records across turns.
"""

from __future__ import annotations

from app.schemas import (
    ClaimVerdict,
    ContradictionRecord,
    EvidenceEntry,
    ExtractedClaim,
    GraphNodeState,
    NodeStatus,
    SessionState,
    TopicPack,
)

# Priority order when aggregating a node's overall status from its evidence.
# Contradictions and misconceptions stay visible until explicitly resolved by newer evidence.
_VERDICT_TO_STATUS: dict[str, NodeStatus] = {
    "contradicted": "contradicted",
    "misconception": "misconception",
    "partial": "partial",
    "uncertain": "uncertain",
    "supported": "supported",
}


def init_graph_nodes(topic: TopicPack) -> dict[str, GraphNodeState]:
    """Create initial unexplored state for every concept node in a TopicPack."""
    return {
        node.node_id: GraphNodeState(
            node_id=node.node_id,
            label=node.label,
            status="unexplored",
            missing_points=list(node.expected_points),
        )
        for node in topic.concepts
    }


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        norm = item.strip()
        key = norm.lower()
        if norm and key not in seen:
            seen.add(key)
            out.append(norm)
    return out


def _compute_node_status(node_state: GraphNodeState) -> NodeStatus:
    if not node_state.evidence:
        return "unexplored"

    latest = node_state.evidence[-1]
    has_recent_correction = latest.verdict == "supported" and not node_state.missing_points

    verdicts = {e.verdict for e in node_state.evidence}
    if latest.verdict == "contradicted":
        return "contradicted"
    if latest.verdict == "misconception":
        return "misconception"
    if has_recent_correction:
        return "supported"
    if "contradicted" in verdicts and latest.verdict != "supported":
        return "contradicted"
    if "misconception" in verdicts and latest.verdict != "supported":
        return "misconception"
    if "partial" in verdicts or (latest.verdict == "supported" and node_state.missing_points):
        return "partial"
    if latest.verdict == "uncertain" and "supported" not in verdicts:
        return "uncertain"
    return _VERDICT_TO_STATUS.get(latest.verdict, "uncertain")


def apply_extraction_preview(
    session: SessionState,
    claims: list[ExtractedClaim],
    turn_number: int,
) -> list[str]:
    """Lightweight Step 3B touch executed in parallel with Step 3A: record which nodes were mentioned."""
    touched: list[str] = []
    for claim in claims:
        for nid in claim.target_node_ids:
            if nid in session.nodes:
                session.nodes[nid].last_updated_turn = turn_number
                if nid not in touched:
                    touched.append(nid)
    return touched


def apply_verdicts_to_graph(
    *,
    session: SessionState,
    topic: TopicPack,
    verdicts: list[ClaimVerdict],
    turn_number: int,
) -> None:
    """Apply judged ClaimVerdicts into the SessionState knowledge graph."""
    concept_map = topic.get_concept_map()

    # Map claim_id -> (turn_number, quote) from existing evidence for contradiction lookup
    prior_lookup: dict[str, tuple[int, str]] = {}
    for node_state in session.nodes.values():
        for entry in node_state.evidence:
            prior_lookup[entry.claim_id] = (entry.turn_number, entry.user_quote)

    for v in verdicts:
        node_state = session.nodes.get(v.node_id)
        if not node_state:
            continue

        entry = EvidenceEntry(
            turn_number=turn_number,
            claim_id=v.claim_id,
            node_id=v.node_id,
            verdict=v.verdict,
            user_quote=v.user_quote,
            canonical_text=v.canonical_text,
            ref_ids=list(v.ref_ids),
            rationale=v.rationale,
            contradicts_quote=v.contradicts_quote,
        )
        node_state.evidence.append(entry)
        node_state.last_updated_turn = turn_number

        # Update covered/missing points cleanly
        if v.covered_points:
            node_state.covered_points = _dedupe_preserve(
                node_state.covered_points + v.covered_points
            )
            covered_lower = {p.lower() for p in node_state.covered_points}
            node_state.missing_points = [
                p for p in node_state.missing_points if p.lower() not in covered_lower
            ]
        if v.missing_points and v.verdict != "supported":
            covered_lower = {p.lower() for p in node_state.covered_points}
            merged_missing = _dedupe_preserve(node_state.missing_points + v.missing_points)
            node_state.missing_points = [
                p for p in merged_missing if p.lower() not in covered_lower
            ]
        elif v.verdict == "supported" and not v.missing_points:
            # If the judge marks supported with no missing points, clear remaining expected points
            # only if we have matched at least the expected count or no explicit gap remains
            concept = concept_map.get(v.node_id)
            if concept and len(node_state.covered_points) >= len(concept.expected_points):
                node_state.missing_points = []

        # Record explicit contradictions
        if v.verdict == "contradicted":
            turn_a, quote_a = prior_lookup.get(
                v.contradicts_claim_id or "",
                (max(1, turn_number - 1), v.contradicts_quote or "earlier statement"),
            )
            cid = f"contra_{len(session.contradictions) + 1}"
            session.contradictions.append(
                ContradictionRecord(
                    contradiction_id=cid,
                    node_id=v.node_id,
                    turn_a=turn_a,
                    quote_a=quote_a,
                    turn_b=turn_number,
                    quote_b=v.user_quote,
                    explanation=v.rationale,
                    resolved=False,
                )
            )
        elif v.verdict == "supported":
            # Mark any open contradiction on this node as resolved when clearly corrected
            for contra in session.contradictions:
                if contra.node_id == v.node_id and not contra.resolved:
                    contra.resolved = True

        node_state.status = _compute_node_status(node_state)
        prior_lookup[v.claim_id] = (turn_number, v.user_quote)


def coverage_summary(session: SessionState) -> dict[str, int]:
    """Return simple counts per node status (never invented percentage mastery)."""
    counts: dict[str, int] = {
        "total": len(session.nodes),
        "unexplored": 0,
        "partial": 0,
        "supported": 0,
        "misconception": 0,
        "contradicted": 0,
        "uncertain": 0,
    }
    for node_state in session.nodes.values():
        counts[node_state.status] = counts.get(node_state.status, 0) + 1
    return counts
