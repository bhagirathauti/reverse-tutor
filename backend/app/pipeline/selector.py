"""Step 4: Adaptive Question Selector.

Chooses the highest-value next concept node and one of the 6 cross-questioning
strategies using deterministic graph rules, prerequisite awareness, retry caps,
and explicit stopping criteria. Never passes reference answers into Step 5.
"""

from __future__ import annotations

from app.schemas import (
    ConceptNode,
    QuestionPlan,
    QuestionStrategy,
    SessionState,
    TopicPack,
)


def _prereqs_touched(node: ConceptNode, session: SessionState) -> bool:
    for pre_id in node.prerequisites:
        pre_state = session.nodes.get(pre_id)
        if pre_state and pre_state.status == "unexplored":
            return False
    return True


def _pick_strategy(
    node: ConceptNode,
    session: SessionState,
    recent_strategies: list[QuestionStrategy],
) -> QuestionStrategy:
    """Pick the most informative questioning strategy for this node's current state."""
    state = session.nodes[node.node_id]

    # Prefer node-specific strategies when valid, avoiding repeating the exact last strategy
    candidates: list[QuestionStrategy] = []
    if state.status == "misconception":
        candidates = ["counterexample", "clarification", "causal_reasoning"]
    elif state.status == "partial":
        candidates = list(node.preferred_strategies) + ["causal_reasoning", "counterexample"]
    elif state.status == "uncertain":
        candidates = ["clarification", "practical_application"]
    else:
        # Unexplored node
        candidates = list(node.preferred_strategies) + ["clarification"]

    # If the topic has a concrete scenario and practical_application hasn't been used recently, allow it
    if (
        node.preferred_strategies
        and "practical_application" in node.preferred_strategies
        and state.status in ("partial", "unexplored")
    ):
        candidates = ["practical_application"] + candidates

    # Dedupe preserving priority
    deduped: list[QuestionStrategy] = []
    for s in candidates:
        if s not in deduped:
            deduped.append(s)

    last_strategy = recent_strategies[-1] if recent_strategies else None
    for s in deduped:
        if s != last_strategy:
            return s
    return deduped[0] if deduped else "clarification"


def select_next_question(
    *,
    session: SessionState,
    topic: TopicPack,
) -> QuestionPlan:
    """Select the next target node + strategy, or decide to end the session."""
    if session.turn_count >= session.max_turns:
        return QuestionPlan(
            should_end=True,
            end_reason="max_turns_reached",
            reason=f"Reached the session limit of {session.max_turns} teacher turns.",
        )

    max_probes = topic.max_probes_per_node
    recent_strategies: list[QuestionStrategy] = [
        t.strategy for t in session.turns if t.role == "beginner" and t.strategy is not None
    ]

    # 1. Highest priority: unresolved contradiction (Contradiction Detection strategy)
    for contra in session.contradictions:
        if not contra.resolved:
            node_state = session.nodes.get(contra.node_id)
            if node_state and node_state.probe_count < max_probes:
                node = topic.get_concept_map()[contra.node_id]
                return QuestionPlan(
                    should_end=False,
                    target_node_id=node.node_id,
                    target_node_label=node.label,
                    strategy="contradiction_detection",
                    focus_hint=(
                        "Gently point out that two earlier remarks seemed to conflict and "
                        "ask the teacher to clarify which one holds."
                    ),
                    contradiction_to_probe=contra,
                    reason=f"Unresolved contradiction detected on '{node.label}'.",
                )

    # 2. Eligible nodes that have not hit the per-node retry cap
    eligible_nodes: list[ConceptNode] = [
        c
        for c in topic.concepts
        if session.nodes[c.node_id].status != "supported"
        and session.nodes[c.node_id].probe_count < max_probes
    ]

    if not eligible_nodes:
        all_supported = all(n.status == "supported" for n in session.nodes.values())
        return QuestionPlan(
            should_end=True,
            end_reason="mastery_achieved" if all_supported else "graph_exhausted",
            reason=(
                "Every concept node is supported by evidence."
                if all_supported
                else "All remaining concept nodes reached the per-node probe cap."
            ),
        )

    # Rank eligible nodes:
    # - Status urgency: misconception (3) > partial (2) > uncertain (2) > unexplored (1)
    # - Prerequisites already explored (bonus)
    # - Node priority (1..5)
    # - Fewer probes so far
    urgency_map = {
        "contradicted": 4,
        "misconception": 3,
        "partial": 2,
        "uncertain": 2,
        "unexplored": 1,
        "supported": 0,
    }

    def score_node(node: ConceptNode) -> tuple[int, int, int, int]:
        st = session.nodes[node.node_id]
        prereq_ready = 1 if _prereqs_touched(node, session) else 0
        urgency = urgency_map.get(st.status, 1)
        return (prereq_ready, urgency, node.priority, -st.probe_count)

    best_node = max(eligible_nodes, key=score_node)
    strategy = _pick_strategy(best_node, session, recent_strategies)

    # Build a strictly answer-blind focus hint
    focus_hint = best_node.probe_focus_hint or (
        f"Ask a curious beginner question about '{best_node.label}'."
    )
    if strategy == "knowledge_transfer":
        focus_hint = (
            f"Ask whether the same idea behind '{best_node.label}' would carry over "
            "to a different system, database, or real-world context."
        )
    elif strategy == "practical_application" and topic.application_scenario:
        focus_hint = (
            f"Use this concrete scenario briefly and ask what the teacher would do: "
            f"{topic.application_scenario}"
        )

    st_status = session.nodes[best_node.node_id].status
    return QuestionPlan(
        should_end=False,
        target_node_id=best_node.node_id,
        target_node_label=best_node.label,
        strategy=strategy,
        focus_hint=focus_hint,
        reason=(
            f"Selected '{best_node.label}' (status={st_status}, "
            f"probes={session.nodes[best_node.node_id].probe_count}/{max_probes}) "
            f"with strategy '{strategy}'."
        ),
    )
