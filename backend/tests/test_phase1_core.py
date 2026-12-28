"""Offline unit & integration tests for ReverseTutor Phase 0 + Phase 1.

Runs without requiring a live SARVAM_API_KEY by injecting a scripted fake LLM client.
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from typing import Any, Optional, TypeVar

from pydantic import BaseModel

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.pipeline.beginner import build_beginner_messages
from app.pipeline.graph import apply_verdicts_to_graph, init_graph_nodes
from app.pipeline.orchestrator import create_session, process_teacher_turn
from app.pipeline.selector import select_next_question
from app.schemas import (
    ClaimVerdict,
    ExtractedClaim,
    ExtractionResult,
    JudgmentResult,
    QuestionPlan,
    TopicPack,
)
from app.topic_loader import get_topic, list_topics

T = TypeVar("T", bound=BaseModel)


class FakeLLM:
    """Deterministic fake LLM that captures prompts for safety assertions."""

    def __init__(self, json_queue: list[BaseModel], text_queue: list[str]) -> None:
        self.json_queue = list(json_queue)
        self.text_queue = list(text_queue)
        self.captured_text_messages: list[list[dict[str, str]]] = []

    async def chat_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        model: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        reasoning_effort: str = "low",
    ) -> tuple[T, int]:
        if not self.json_queue:
            raise AssertionError(f"FakeLLM ran out of JSON responses for {response_model}")
        item = self.json_queue.pop(0)
        assert isinstance(item, response_model), f"Expected {response_model}, got {type(item)}"
        return item, 12  # type: ignore[return-value]

    async def chat_text(
        self,
        *,
        messages: list[dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.6,
        max_tokens: int = 256,
        reasoning_effort: str = "none",
    ) -> tuple[str, int]:
        self.captured_text_messages.append(messages)
        if not self.text_queue:
            raise AssertionError("FakeLLM ran out of text responses")
        return self.text_queue.pop(0), 8


class TestReverseTutorCore(unittest.TestCase):
    def test_topic_packs_valid(self) -> None:
        topics = list_topics()
        ids = {t.topic_id for t in topics}
        self.assertIn("database_indexing", ids)
        self.assertIn("http_caching", ids)

    def test_topic_pack_rejects_bad_ref_id(self) -> None:
        data = get_topic("database_indexing").model_dump()
        data["concepts"][0]["ref_ids"] = ["nonexistent_ref"]
        with self.assertRaises(ValueError):
            TopicPack.model_validate(data)

    def test_topic_pack_rejects_cycle(self) -> None:
        data = get_topic("database_indexing").model_dump()
        data["concepts"][0]["prerequisites"] = [data["concepts"][1]["node_id"]]
        with self.assertRaises(ValueError):
            TopicPack.model_validate(data)

    def test_beginner_prompt_is_reference_blind(self) -> None:
        topic = get_topic("database_indexing")
        write_node = topic.get_concept_map()["write_tradeoff"]
        write_ref = topic.get_reference_map()["db_ref_03"]

        plan = QuestionPlan(
            target_node_id=write_node.node_id,
            target_node_label=write_node.label,
            strategy="counterexample",
            focus_hint=write_node.probe_focus_hint,
        )
        messages = build_beginner_messages(
            topic_title=topic.title,
            language="en",
            plan=plan,
            recent_turns=[],
        )
        combined = "\n".join(m["content"] for m in messages)
        # Ensure hidden reference snippet text and expected answers never leak into Step 5
        self.assertNotIn("page splits", combined)
        self.assertNotIn("rebalancing", combined)
        self.assertNotIn(write_ref.text, combined)
        self.assertNotIn("lock/maintenance overhead", combined)

    def test_hallucinated_ref_id_downgraded_to_uncertain(self) -> None:
        topic = get_topic("database_indexing")
        session = create_session(topic=topic)

        fake = FakeLLM(
            json_queue=[
                ExtractionResult(
                    claims=[
                        ExtractedClaim(
                            claim_id="t1_c1",
                            canonical_text="Indexes eliminate all disk usage.",
                            original_quote="Indexes eliminate all disk usage.",
                            target_node_ids=["storage_overhead"],
                        )
                    ]
                ),
                JudgmentResult(
                    verdicts=[
                        ClaimVerdict(
                            claim_id="t1_c1",
                            node_id="storage_overhead",
                            verdict="supported",
                            ref_ids=["fake_hallucinated_ref"],
                            user_quote="Indexes eliminate all disk usage.",
                            canonical_text="Indexes eliminate all disk usage.",
                            rationale="Made up citation.",
                        )
                    ]
                ),
            ],
            text_queue=["Why wouldn't we just index every single column then?"],
        )

        outcome = asyncio.run(
            process_teacher_turn(
                llm=fake,
                session=session,
                topic=topic,
                teacher_text="Indexes eliminate all disk usage.",
            )
        )
        v = outcome.session.nodes["storage_overhead"].evidence[0]
        self.assertEqual(v.verdict, "uncertain")
        self.assertEqual(v.ref_ids, [])

    def test_contradiction_triggers_contradiction_detection_strategy(self) -> None:
        topic = get_topic("database_indexing")
        session = create_session(topic=topic)

        apply_verdicts_to_graph(
            session=session,
            topic=topic,
            turn_number=1,
            verdicts=[
                ClaimVerdict(
                    claim_id="t1_c1",
                    node_id="write_tradeoff",
                    verdict="supported",
                    ref_ids=["db_ref_03"],
                    user_quote="Inserts update indexes and slow writes down.",
                    canonical_text="Inserts update indexes and slow writes.",
                    rationale="Supported by db_ref_03.",
                )
            ],
        )
        apply_verdicts_to_graph(
            session=session,
            topic=topic,
            turn_number=2,
            verdicts=[
                ClaimVerdict(
                    claim_id="t2_c1",
                    node_id="write_tradeoff",
                    verdict="contradicted",
                    ref_ids=["db_ref_03"],
                    user_quote="Writes never touch indexes at all.",
                    canonical_text="Writes never touch indexes.",
                    rationale="Conflicts with Turn 1 claim.",
                    contradicts_claim_id="t1_c1",
                    contradicts_quote="Inserts update indexes and slow writes down.",
                )
            ],
        )

        self.assertEqual(session.nodes["write_tradeoff"].status, "contradicted")
        self.assertEqual(len(session.contradictions), 1)
        plan = select_next_question(session=session, topic=topic)
        self.assertFalse(plan.should_end)
        self.assertEqual(plan.strategy, "contradiction_detection")
        self.assertEqual(plan.target_node_id, "write_tradeoff")

    def test_full_orchestrated_turn_and_max_turns_report(self) -> None:
        topic = get_topic("database_indexing")
        session = create_session(topic=topic, max_turns=1)

        fake = FakeLLM(
            json_queue=[
                ExtractionResult(
                    claims=[
                        ExtractedClaim(
                            claim_id="t1_c1",
                            canonical_text="An index avoids scanning the entire table.",
                            original_quote="An index helps a database retrieve records faster without scanning the entire table.",
                            target_node_ids=["core_purpose"],
                        )
                    ]
                ),
                JudgmentResult(
                    verdicts=[
                        ClaimVerdict(
                            claim_id="t1_c1",
                            node_id="core_purpose",
                            verdict="supported",
                            ref_ids=["db_ref_01"],
                            user_quote="An index helps a database retrieve records faster without scanning the entire table.",
                            canonical_text="An index avoids scanning the entire table.",
                            rationale="Accurately describes avoiding full table scans.",
                            covered_points=["Avoids full table scans for selective queries"],
                        )
                    ]
                ),
            ],
            text_queue=[],
        )

        outcome = asyncio.run(
            process_teacher_turn(
                llm=fake,
                session=session,
                topic=topic,
                teacher_text="An index helps a database retrieve records faster without scanning the entire table.",
            )
        )
        self.assertEqual(outcome.session.status, "ended")
        self.assertEqual(outcome.plan.end_reason, "max_turns_reached")
        self.assertIsNotNone(outcome.report)
        assert outcome.report is not None
        self.assertEqual(len(outcome.report.evidence_trail), 1)
        self.assertEqual(outcome.report.evidence_trail[0].ref_ids, ["db_ref_01"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
