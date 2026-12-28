"""Quick live end-to-end verification of the Phase 1 ReverseTutor pipeline."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.pipeline.orchestrator import (
    create_session,
    end_session_with_report,
    process_teacher_turn,
)
from app.sarvam_client import SarvamService
from app.topic_loader import get_topic


async def main() -> None:
    svc = SarvamService()
    topic = get_topic("database_indexing")
    sess = create_session(topic=topic, language="en")

    print("--- Turn 1 (Proposal example opening) ---")
    o1 = await process_teacher_turn(
        llm=svc,
        session=sess,
        topic=topic,
        teacher_text="An index helps a database retrieve records faster without scanning the entire table.",
    )
    print("Extracted:", [c.model_dump() for c in o1.session.turns[-2].extracted_claims])
    print("Verdicts:", [(v.node_id, v.verdict, v.ref_ids) for v in o1.session.turns[-2].verdicts])
    print(f"Beginner [{o1.plan.strategy} -> {o1.plan.target_node_id}]: {o1.beginner_turn.text}")
    print("Latency (ms):", o1.latency_ms)

    print("\n--- Turn 2 (Storage + injected misconception on updates) ---")
    o2 = await process_teacher_turn(
        llm=svc,
        session=o1.session,
        topic=topic,
        teacher_text="Because indexes consume additional storage, and updates never touch indexes.",
    )
    print("Extracted:", [c.model_dump() for c in o2.session.turns[-2].extracted_claims])
    print("Verdicts:", [(v.node_id, v.verdict, v.ref_ids) for v in o2.session.turns[-2].verdicts])
    print(f"Beginner [{o2.plan.strategy} -> {o2.plan.target_node_id}]: {o2.beginner_turn.text}")
    print("Latency (ms):", o2.latency_ms)

    print("\n--- Final Report ---")
    _, rep, rms = await end_session_with_report(llm=svc, session=o2.session, topic=topic)
    print(f"Report latency (ms): {rms}")
    print("Coverage:", rep.coverage_summary)
    print("Overview:", rep.overview)
    print("Revision:", rep.recommended_revision)


if __name__ == "__main__":
    asyncio.run(main())
