"""Orchestrates a complete ReverseTutor session turn-by-turn."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass

from app.pipeline.beginner import generate_beginner_question
from app.pipeline.extractor import extract_claims
from app.pipeline.graph import (
    apply_extraction_preview,
    apply_verdicts_to_graph,
    init_graph_nodes,
)
from app.pipeline.judge import judge_claims
from app.pipeline.report import generate_final_report
from app.pipeline.selector import select_next_question
from app.sarvam_client import LLMClientProtocol
from app.schemas import (
    ChatTurn,
    FinalReport,
    LanguageCode,
    QuestionPlan,
    SessionState,
    TopicPack,
)


@dataclass
class TurnOutcome:
    session: SessionState
    plan: QuestionPlan
    beginner_turn: ChatTurn | None
    report: FinalReport | None
    latency_ms: dict[str, int]


def create_session(
    *,
    topic: TopicPack,
    language: LanguageCode = "en",
    max_turns: int | None = None,
) -> SessionState:
    """Create a fresh SessionState initialized from a validated TopicPack."""
    return SessionState(
        session_id=uuid.uuid4().hex[:12],
        topic_id=topic.topic_id,
        language=language,
        max_turns=max_turns or topic.max_turns,
        nodes=init_graph_nodes(topic),
    )


async def process_teacher_turn(
    *,
    llm: LLMClientProtocol,
    session: SessionState,
    topic: TopicPack,
    teacher_text: str,
    stt_latency_ms: int = 0,
) -> TurnOutcome:
    """Run Steps 2 -> (3A || 3B) -> 4 -> 5 (or Step 6 if stopping rule triggers)."""
    if session.status == "ended":
        raise ValueError("Session has already ended.")

    total_start = time.perf_counter()
    latency_ms: dict[str, int] = {}
    if stt_latency_ms:
        latency_ms["stt"] = stt_latency_ms

    turn_number = session.turn_count + 1
    last_beginner_q = next(
        (t.text for t in reversed(session.turns) if t.role == "beginner"),
        None,
    )

    # Step 2: Claim & concept extraction
    extraction, extract_ms = await extract_claims(
        llm=llm,
        topic=topic,
        teacher_text=teacher_text,
        turn_number=turn_number,
        language=session.language,
        last_beginner_question=last_beginner_q,
    )
    latency_ms["extract"] = extract_ms

    # Steps 3A & 3B in parallel (Judge coroutine + extraction graph preview)
    # Run the lightweight in-memory graph preview directly on the event loop
    # to avoid unnecessary thread-pool overhead and keep SessionState single-threaded.
    async def _preview_step() -> list[str]:
        return apply_extraction_preview(session, extraction.claims, turn_number)

    judge_task = judge_claims(
        llm=llm,
        topic=topic,
        session=session,
        claims=extraction.claims,
    )
    (judgment, judge_ms), _touched = await asyncio.gather(judge_task, _preview_step())
    latency_ms["judge"] = judge_ms

    # Finalize Step 3B with judged verdicts & contradictions
    apply_verdicts_to_graph(
        session=session,
        topic=topic,
        verdicts=judgment.verdicts,
        turn_number=turn_number,
    )

    # Record teacher turn
    teacher_turn = ChatTurn(
        turn_number=turn_number,
        role="teacher",
        text=teacher_text,
        language=session.language,
        extracted_claims=extraction.claims,
        verdicts=judgment.verdicts,
        latency_ms={"extract": extract_ms, "judge": judge_ms},
    )
    session.turns.append(teacher_turn)
    session.turn_count = turn_number

    # Step 4: Adaptive Question Selector
    plan = select_next_question(session=session, topic=topic)

    beginner_turn: ChatTurn | None = None
    report: FinalReport | None = None

    if plan.should_end:
        session.status = "ended"
        session.end_reason = plan.end_reason or "completed"
        report, report_ms = await generate_final_report(
            llm=llm,
            session=session,
            topic=topic,
        )
        latency_ms["report"] = report_ms
    else:
        # Increment probe counter on the selected target node
        if plan.target_node_id and plan.target_node_id in session.nodes:
            session.nodes[plan.target_node_id].probe_count += 1

        # Step 5: Reference-blinded AI Beginner question generation
        question_text, beginner_ms = await generate_beginner_question(
            llm=llm,
            topic_title=topic.title,
            language=session.language,
            plan=plan,
            recent_turns=session.turns,
        )
        latency_ms["beginner"] = beginner_ms

        beginner_turn = ChatTurn(
            turn_number=turn_number,
            role="beginner",
            text=question_text,
            language=session.language,
            strategy=plan.strategy,
            target_node_id=plan.target_node_id,
            latency_ms={"beginner": beginner_ms},
        )
        session.turns.append(beginner_turn)

    latency_ms["total"] = int((time.perf_counter() - total_start) * 1000)
    return TurnOutcome(
        session=session,
        plan=plan,
        beginner_turn=beginner_turn,
        report=report,
        latency_ms=latency_ms,
    )


async def end_session_with_report(
    *,
    llm: LLMClientProtocol | None,
    session: SessionState,
    topic: TopicPack,
    reason: str = "ended_by_user",
) -> tuple[SessionState, FinalReport, int]:
    """Terminate an active session and return its evidence-grounded report."""
    session.status = "ended"
    session.end_reason = session.end_reason or reason
    report, report_ms = await generate_final_report(
        llm=llm,
        session=session,
        topic=topic,
    )
    return session, report, report_ms
