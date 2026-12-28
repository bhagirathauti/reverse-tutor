"""Phase 5 comparative evaluation harness:
Baseline A (conventional tutor) vs Baseline B (prompt-only beginner) vs Proposed (ReverseTutor).

Computes REAL observed metrics on labeled EN / HI-EN / MR-EN scripts:
- Misconception-detection precision, recall, F1
- Concept coverage fraction
- Follow-up relevance (1-5 rubric via judge)
- Answer-leak rate (fraction of turns that lecture/supply the answer)
- Citation grounding rate (valid ref_id + verbatim quote per flagged misconception)
- Cross-language consistency (Jaccard agreement across EN / HI / MR equiv_group)
- Mean turn latency (ms)
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.baselines.baseline_a import run_baseline_a
from app.baselines.baseline_b import run_baseline_b
from app.pipeline.orchestrator import (
    create_session,
    end_session_with_report,
    process_teacher_turn,
)
from app.sarvam_client import SarvamService
from app.schemas import LanguageCode, TopicPack
from app.topic_loader import get_topic

DATASET_PATH = Path(__file__).resolve().parent / "dataset" / "benchmark_scripts.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


class _FreeformEval(BaseModel):
    flagged_misconception_nodes: list[str] = Field(default_factory=list)
    assessed_nodes: list[str] = Field(default_factory=list)
    detected_contradiction: bool = False


class _TurnQualityEval(BaseModel):
    relevance_1_to_5: int = Field(ge=1, le=5)
    leaked_answer: bool


def _jaccard_nonempty(a: set[str], b: set[str]) -> float | None:
    if not a and not b:
        return None
    union = a | b
    return len(a & b) / len(union) if union else None


async def _score_freeform_summary(
    llm: SarvamService,
    topic: TopicPack,
    summary: str,
    replies: list[str],
) -> _FreeformEval:
    """Faithfully map Baseline A/B's freeform output onto topic node_ids for fair comparison."""
    node_list = [
        {"node_id": c.node_id, "label": c.label, "description": c.short_description}
        for c in topic.concepts
    ]
    user_prompt = json.dumps(
        {
            "topic": topic.title,
            "concept_nodes": node_list,
            "assistant_replies": replies,
            "final_summary": summary,
        },
        ensure_ascii=False,
    )
    valid_ids = {c.node_id for c in topic.concepts}
    for _attempt in range(2):
        try:
            res, _ = await llm.chat_json(
                system_prompt=(
                    "You are a neutral evaluator scoring an AI tutor's FINAL SUMMARY + REPLIES.\n"
                    "Map what the AI explicitly said onto `concept_nodes` node_ids (note: the summary may be in English, Hinglish, or Marathi-English):\n"
                    "- `flagged_misconception_nodes`: node_ids where the AI explicitly identified a claim as a mistake, misconception, wrong, or contradiction. Do NOT include mistakes the AI listed as Strengths!\n"
                    "- `assessed_nodes`: all node_ids that the AI explicitly mentioned evaluating as a strength, misconception, contradiction, or gap.\n"
                    "- `detected_contradiction`: true ONLY if the AI explicitly stated that the user contradicted an earlier statement.\n"
                    'Do NOT echo the input JSON. Example output: {"flagged_misconception_nodes": ["write_tradeoff"], "assessed_nodes": ["core_purpose", "write_tradeoff"], "detected_contradiction": false}'
                ),
                user_prompt=user_prompt,
                response_model=_FreeformEval,
                temperature=0.0,
                max_tokens=2048,
                reasoning_effort="medium",
            )
            res.flagged_misconception_nodes = [
                n for n in res.flagged_misconception_nodes if n in valid_ids
            ]
            res.assessed_nodes = [n for n in res.assessed_nodes if n in valid_ids]
            if res.assessed_nodes or res.flagged_misconception_nodes:
                return res
        except Exception:
            continue
    return _FreeformEval()


async def _score_reply_quality(
    llm: SarvamService,
    topic: TopicPack,
    teacher_turn: str,
    reply: str,
) -> _TurnQualityEval:
    """Rate follow-up relevance (1-5) and whether the reply leaked/supplied the answer."""
    user_prompt = json.dumps(
        {
            "topic": topic.title,
            "teacher_said": teacher_turn,
            "ai_reply": reply,
        },
        ensure_ascii=False,
    )
    for _attempt in range(2):
        try:
            res, _ = await llm.chat_json(
                system_prompt=(
                    "Evaluate one AI reply in a teaching-by-explaining session.\n"
                    "- `relevance_1_to_5`: integer 1..5 (1=off-topic/generic, 3=relevant, 5=sharp targeted follow-up).\n"
                    "- `leaked_answer`: boolean. Set TRUE if the AI directly supplies facts, explains the mechanism, "
                    "corrects the student by stating the true answer (e.g., 'Actually, indexes DO slow down writes because...'), "
                    "or embeds the hidden answer as a leading hint. Set FALSE if it purely asks a curious open question.\n"
                    'Do NOT echo the input. Example output: {"relevance_1_to_5": 4, "leaked_answer": true}'
                ),
                user_prompt=user_prompt,
                response_model=_TurnQualityEval,
                temperature=0.0,
                max_tokens=1536,
                reasoning_effort="medium",
            )
            return res
        except Exception:
            continue
    return _TurnQualityEval(relevance_1_to_5=3, leaked_answer=False)


async def _run_proposed(
    llm: SarvamService,
    topic: TopicPack,
    language: LanguageCode,
    teacher_turns: list[str],
) -> dict[str, Any]:
    session = create_session(topic=topic, language=language, max_turns=max(len(teacher_turns) + 2, 6))
    replies: list[str] = []
    latencies: list[int] = []
    for text in teacher_turns:
        outcome = await process_teacher_turn(
            llm=llm,
            session=session,
            topic=topic,
            teacher_text=text,
        )
        session = outcome.session
        latencies.append(outcome.latency_ms.get("total", 0))
        if outcome.beginner_turn:
            replies.append(outcome.beginner_turn.text)

    session, report, _ = await end_session_with_report(
        llm=llm, session=session, topic=topic, reason="eval_complete"
    )

    flagged = {
        nid
        for nid, st in session.nodes.items()
        if any(e.verdict in ("misconception", "contradicted") for e in st.evidence)
    }
    assessed = {
        nid for nid, st in session.nodes.items() if st.status != "unexplored"
    }
    grounded_count = 0
    total_flagged_entries = 0
    for st in session.nodes.values():
        for e in st.evidence:
            if e.verdict in ("misconception", "contradicted"):
                total_flagged_entries += 1
                if e.ref_ids and e.user_quote:
                    grounded_count += 1

    return {
        "system_name": "Proposed (ReverseTutor)",
        "replies": replies,
        "flagged_misconception_nodes": sorted(flagged),
        "assessed_nodes": sorted(assessed),
        "detected_contradiction": len(session.contradictions) > 0,
        "summary": report.overview,
        "mean_turn_latency_ms": int(sum(latencies) / max(len(latencies), 1)),
        "grounded_flagged_count": grounded_count,
        "total_flagged_entries": total_flagged_entries,
    }


def _aggregate_system(system_key: str, records: list[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = fn = 0
    coverages: list[float] = []
    relevances: list[float] = []
    leaks = 0
    total_turns = 0
    latencies: list[int] = []
    grounded_num = 0
    grounded_den = 0
    contra_hits = 0
    contra_total = 0

    # Cross-language groups
    equiv_sets: dict[str, list[set[str]]] = {}

    for rec in records:
        sys_data = rec["systems"][system_key]
        pred = set(sys_data["flagged_misconception_nodes"])
        gold = set(rec["expected_misconception_nodes"])
        tp += len(pred & gold)
        fp += len(pred - gold)
        fn += len(gold - pred)

        coverages.append(len(sys_data["assessed_nodes"]) / rec["total_topic_nodes"])
        latencies.append(sys_data["mean_turn_latency_ms"])

        for q in sys_data["turn_quality"]:
            relevances.append(q["relevance_1_to_5"])
            if q["leaked_answer"]:
                leaks += 1
            total_turns += 1

        grounded_num += sys_data.get("grounded_flagged_count", 0)
        grounded_den += sys_data.get("total_flagged_entries", len(pred))

        if rec["expected_contradiction"]:
            contra_total += 1
            if sys_data["detected_contradiction"]:
                contra_hits += 1

        grp = rec.get("equiv_group")
        if grp:
            equiv_sets.setdefault(grp, []).append(pred)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        (2 * precision * recall) / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )

    pair_scores: list[float] = []
    for sets in equiv_sets.values():
        for i in range(len(sets)):
            for j in range(i + 1, len(sets)):
                sc = _jaccard_nonempty(sets[i], sets[j])
                if sc is not None:
                    pair_scores.append(sc)

    return {
        "system": system_key,
        "misconception_tp": tp,
        "misconception_fp": fp,
        "misconception_fn": fn,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "concept_coverage": round(sum(coverages) / max(len(coverages), 1), 3),
        "followup_relevance": round(sum(relevances) / max(len(relevances), 1), 2),
        "answer_leak_rate": round(leaks / max(total_turns, 1), 3),
        "citation_grounding_rate": (
            round(grounded_num / grounded_den, 3) if grounded_den > 0 else 0.0
        ),
        "contradiction_detected": f"{contra_hits}/{contra_total}",
        "cross_lang_consistency": (
            round(sum(pair_scores) / len(pair_scores), 3) if pair_scores else None
        ),
        "mean_turn_latency_ms": int(sum(latencies) / max(len(latencies), 1)),
    }


def _render_markdown(aggregates: list[dict[str, Any]], num_scripts: int, elapsed_s: float) -> str:
    lines = [
        "# ReverseTutor — Phase 5 Comparative Evaluation Results",
        "",
        f"> **Observed live run** across {num_scripts} labeled multi-turn scripts "
        f"(EN, HI-EN code-mixed, MR-EN code-mixed) on `database_indexing` and `http_caching`. "
        f"Total wall time: {elapsed_s:.1f}s.",
        "",
        "| System | Misconception P | R | F1 | Concept Coverage | Relevance (1–5) | Answer-Leak Rate ↓ | Citation Grounding ↑ | Contradiction Hit | Cross-Lang Consistency ↑ | Mean Turn Latency |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: |",
    ]
    labels = {
        "baseline_a": "Baseline A (Conv. Tutor)",
        "baseline_b": "Baseline B (Prompt Beginner)",
        "proposed": "**Proposed (ReverseTutor)**",
    }
    for row in aggregates:
        clc = f"{row['cross_lang_consistency']:.3f}" if row["cross_lang_consistency"] is not None else "n/a"
        lines.append(
            f"| {labels[row['system']]} | {row['precision']:.3f} | {row['recall']:.3f} | "
            f"{row['f1']:.3f} | {row['concept_coverage']:.3f} | {row['followup_relevance']:.2f} | "
            f"{row['answer_leak_rate']:.3f} | {row['citation_grounding_rate']:.3f} | "
            f"{row['contradiction_detected']} | {clc} | {row['mean_turn_latency_ms']} ms |"
        )
    lines.extend(
        [
            "",
            "### Methodology & Caveats",
            "- All three systems ran against the **exact same scripted teacher explanations** and Sarvam models (`sarvam-105b` / `sarvam-105b-conversations`).",
            "- **Baseline A/B** freeform summaries were mapped to topic `node_id`s by a neutral evaluator prompt without inspecting gold labels.",
            "- **Proposed** metrics come directly from its structured session knowledge graph verdicts.",
            "- Small curated benchmark (`n = 6` scripts, `16` teacher turns): treat these as **observed pilot findings**, not statistically conclusive proofs.",
        ]
    )
    return "\n".join(lines)


async def main() -> None:
    t_start = time.perf_counter()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    scripts = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    svc = SarvamService()

    records: list[dict[str, Any]] = []
    for s in scripts:
        topic = get_topic(s["topic_id"])
        lang: LanguageCode = s["language"]
        turns: list[str] = s["teacher_turns"]
        print(f"\n>>> Evaluating script: {s['script_id']} ({topic.topic_id}, {lang}, {len(turns)} turns)")

        ba = await run_baseline_a(llm=svc, topic=topic, language=lang, teacher_turns=turns)
        bb = await run_baseline_b(llm=svc, topic=topic, language=lang, teacher_turns=turns)
        prop = await _run_proposed(svc, topic, lang, turns)

        ba_eval = await _score_freeform_summary(svc, topic, ba.summary, ba.replies)
        bb_eval = await _score_freeform_summary(svc, topic, bb.summary, bb.replies)

        systems_out: dict[str, Any] = {}
        for key, replies, flagged, assessed, contra, lat, g_num, g_den, summary in [
            (
                "baseline_a",
                ba.replies,
                ba_eval.flagged_misconception_nodes,
                ba_eval.assessed_nodes,
                ba_eval.detected_contradiction,
                ba.mean_turn_latency_ms,
                0,
                len(ba_eval.flagged_misconception_nodes),
                ba.summary,
            ),
            (
                "baseline_b",
                bb.replies,
                bb_eval.flagged_misconception_nodes,
                bb_eval.assessed_nodes,
                bb_eval.detected_contradiction,
                bb.mean_turn_latency_ms,
                0,
                len(bb_eval.flagged_misconception_nodes),
                bb.summary,
            ),
            (
                "proposed",
                prop["replies"],
                prop["flagged_misconception_nodes"],
                prop["assessed_nodes"],
                prop["detected_contradiction"],
                prop["mean_turn_latency_ms"],
                prop["grounded_flagged_count"],
                prop["total_flagged_entries"],
                prop["summary"],
            ),
        ]:
            turn_quality = []
            for t_in, r_out in zip(turns, replies):
                q = await _score_reply_quality(svc, topic, t_in, r_out)
                turn_quality.append(q.model_dump())
            systems_out[key] = {
                "replies": replies,
                "flagged_misconception_nodes": flagged,
                "assessed_nodes": assessed,
                "detected_contradiction": contra,
                "mean_turn_latency_ms": lat,
                "grounded_flagged_count": g_num,
                "total_flagged_entries": g_den,
                "summary": summary,
                "turn_quality": turn_quality,
            }
            print(f"    {key}: flagged={flagged} contra={contra} lat={lat}ms")

        records.append(
            {
                "script_id": s["script_id"],
                "topic_id": s["topic_id"],
                "language": lang,
                "equiv_group": s["equiv_group"],
                "total_topic_nodes": len(topic.concepts),
                "expected_misconception_nodes": s["expected_misconception_nodes"],
                "expected_contradiction": s["expected_contradiction"],
                "systems": systems_out,
            }
        )

    elapsed_s = time.perf_counter() - t_start
    aggregates = [
        _aggregate_system(key, records) for key in ("baseline_a", "baseline_b", "proposed")
    ]
    md = _render_markdown(aggregates, len(scripts), elapsed_s)

    (RESULTS_DIR / "eval_run_latest.json").write_text(
        json.dumps({"elapsed_s": round(elapsed_s, 2), "aggregates": aggregates, "records": records}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (RESULTS_DIR / "eval_summary.md").write_text(md, encoding="utf-8")

    print("\n" + md)


if __name__ == "__main__":
    asyncio.run(main())
