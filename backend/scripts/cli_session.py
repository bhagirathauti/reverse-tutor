"""Interactive CLI runner for Phase 1 testing against live Sarvam AI APIs.

Usage:
    python scripts/cli_session.py --topic database_indexing --lang en
"""

from __future__ import annotations

import argparse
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
from app.schemas import FinalReport, LanguageCode
from app.session_store import SessionStore
from app.topic_loader import get_topic


def _print_report(report: FinalReport) -> None:
    print("\n" + "=" * 60)
    print(f"FINAL ASSESSMENT — {report.topic_title} ({report.language.upper()})")
    print("=" * 60)
    print(report.overview)
    print("\nCoverage counts:", report.coverage_summary)
    if report.strengths:
        print("\nStrengths:")
        for s in report.strengths:
            print(f"  + {s.label} [{', '.join(s.ref_ids)}]: {s.summary}")
    if report.misconceptions:
        print("\nMisconceptions:")
        for m in report.misconceptions:
            print(f"  ! {m.label} [{', '.join(m.ref_ids)}]: {m.summary}")
    if report.contradictions:
        print("\nContradictions:")
        for c in report.contradictions:
            status = "resolved" if c.resolved else "open"
            print(f"  ? ({status}) Turn {c.turn_a} vs Turn {c.turn_b}: {c.explanation}")
    if report.partial_or_gaps:
        print("\nPartial / Gaps:")
        for g in report.partial_or_gaps:
            print(f"  - {g.label}: {g.summary}")
    if report.uncertain_claims:
        print("\nUncertain Claims:")
        for u in report.uncertain_claims:
            print(f"  ~ {u.label}: {u.summary}")
    print("\nRecommended Revision:")
    for item in report.recommended_revision:
        print(f"  * {item}")


async def main() -> None:
    parser = argparse.ArgumentParser(description="ReverseTutor Phase 1 CLI session")
    parser.add_argument("--topic", default="database_indexing", help="Topic ID")
    parser.add_argument("--lang", default="en", choices=["en", "hi", "mr"])
    args = parser.parse_args()

    topic = get_topic(args.topic)
    lang: LanguageCode = args.lang
    service = SarvamService()
    store = SessionStore()
    session = create_session(topic=topic, language=lang)

    print(f"\n=== ReverseTutor CLI | Topic: {topic.title} | Lang: {lang} ===")
    print("Type your explanation below. Type 'quit' to end early and view your report.\n")

    while session.status == "active":
        teacher_input = input(f"[Turn {session.turn_count + 1}] YOU (Teacher): ").strip()
        if not teacher_input:
            continue
        if teacher_input.lower() in ("quit", "exit", "end"):
            session, report, _ = await end_session_with_report(
                llm=service, session=session, topic=topic
            )
            store.save(session)
            _print_report(report)
            return

        outcome = await process_teacher_turn(
            llm=service,
            session=session,
            topic=topic,
            teacher_text=teacher_input,
        )
        store.save(outcome.session)

        if outcome.report:
            _print_report(outcome.report)
            return

        assert outcome.beginner_turn is not None
        print(
            f"\nAI BEGINNER [{outcome.plan.strategy} -> {outcome.plan.target_node_id}]: "
            f"{outcome.beginner_turn.text}"
        )
        print(f"  (latency ms: {outcome.latency_ms})\n")


if __name__ == "__main__":
    asyncio.run(main())
