"""Core Pydantic v2 contracts for ReverseTutor."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator

LanguageCode = Literal["en", "hi", "mr"]

VerdictType = Literal[
    "supported",
    "partial",
    "misconception",
    "contradicted",
    "uncertain",
]

NodeStatus = Literal[
    "unexplored",
    "partial",
    "supported",
    "misconception",
    "contradicted",
    "uncertain",
]

QuestionStrategy = Literal[
    "clarification",
    "causal_reasoning",
    "counterexample",
    "practical_application",
    "contradiction_detection",
    "knowledge_transfer",
]

ALL_QUESTION_STRATEGIES: tuple[QuestionStrategy, ...] = (
    "clarification",
    "causal_reasoning",
    "counterexample",
    "practical_application",
    "contradiction_detection",
    "knowledge_transfer",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Curated Topic Pack (Static Knowledge Graph + Ground-Truth References)
# ---------------------------------------------------------------------------


class ReferenceSnippet(BaseModel):
    """Curated, citable reference snippet with a stable ID."""

    ref_id: str = Field(..., description="Stable ID cited in verdicts and reports.")
    title: str
    text: str
    source: str = Field(default="Curated Topic Reference")


class ConceptNode(BaseModel):
    """A single concept node in a topic's prerequisite DAG."""

    node_id: str
    label: str
    short_description: str
    prerequisites: list[str] = Field(default_factory=list)
    expected_points: list[str] = Field(
        default_factory=list,
        description="Key factual ideas a strong explanation should cover.",
    )
    common_misconceptions: list[str] = Field(
        default_factory=list,
        description="Frequent errors used for targeted judging and eval.",
    )
    ref_ids: list[str] = Field(default_factory=list)
    priority: int = Field(
        default=1,
        ge=1,
        le=5,
        description="Higher priority = probed earlier when prerequisites are met.",
    )
    preferred_strategies: list[QuestionStrategy] = Field(
        default_factory=lambda: ["clarification", "causal_reasoning"]
    )
    probe_focus_hint: str = Field(
        default="",
        description="Answer-blind guidance for Step 5 so the beginner does not leak answers.",
    )


class TopicPack(BaseModel):
    """Complete curated topic definition with referential integrity validation."""

    topic_id: str
    title: str
    description: str
    default_language: LanguageCode = "en"
    stt_keyterms: list[str] = Field(
        default_factory=list,
        description="Domain terms passed to Saaras v4 keyterm boosting.",
    )
    references: list[ReferenceSnippet]
    concepts: list[ConceptNode]
    max_turns: int = Field(default=8, ge=3, le=20)
    max_probes_per_node: int = Field(default=2, ge=1, le=4)
    application_scenario: Optional[str] = Field(
        default=None,
        description="Short concrete scenario used by the practical_application strategy.",
    )

    def get_reference_map(self) -> dict[str, ReferenceSnippet]:
        return {ref.ref_id: ref for ref in self.references}

    def get_concept_map(self) -> dict[str, ConceptNode]:
        return {node.node_id: node for node in self.concepts}

    @model_validator(mode="after")
    def validate_graph_integrity(self) -> "TopicPack":
        ref_ids = [r.ref_id for r in self.references]
        if len(ref_ids) != len(set(ref_ids)):
            raise ValueError(f"Duplicate ref_id in topic '{self.topic_id}'.")
        ref_id_set = set(ref_ids)

        node_ids = [c.node_id for c in self.concepts]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError(f"Duplicate node_id in topic '{self.topic_id}'.")
        node_id_set = set(node_ids)

        for node in self.concepts:
            missing_refs = [rid for rid in node.ref_ids if rid not in ref_id_set]
            if missing_refs:
                raise ValueError(
                    f"Node '{node.node_id}' cites unknown ref_ids: {missing_refs}"
                )
            missing_prereqs = [p for p in node.prerequisites if p not in node_id_set]
            if missing_prereqs:
                raise ValueError(
                    f"Node '{node.node_id}' references unknown prerequisites: {missing_prereqs}"
                )
            if node.node_id in node.prerequisites:
                raise ValueError(f"Node '{node.node_id}' cannot depend on itself.")

        # Cycle check (DFS 3-color)
        adj = {n.node_id: n.prerequisites for n in self.concepts}
        state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done

        def visit(nid: str) -> None:
            s = state.get(nid, 0)
            if s == 1:
                raise ValueError(f"Cycle detected in prerequisite graph at '{nid}'.")
            if s == 2:
                return
            state[nid] = 1
            for pre in adj[nid]:
                visit(pre)
            state[nid] = 2

        for nid in node_id_set:
            visit(nid)

        return self


# ---------------------------------------------------------------------------
# Pipeline Step 2 & Step 3A: Extraction and Evidence-Grounded Judgment
# ---------------------------------------------------------------------------


class ExtractedClaim(BaseModel):
    """Atomic factual claim extracted from the human teacher's turn."""

    claim_id: str = Field(default="")
    canonical_text: str = Field(
        default="",
        description="Claim normalized into concise English for cross-lingual judging.",
    )
    original_quote: str = Field(
        default="",
        description="Verbatim quote from the teacher's input (preserving HI/MR/code-mix).",
    )
    target_node_ids: list[str] = Field(default_factory=list)
    language_detected: str = Field(default="en")


class ExtractionResult(BaseModel):
    """Structured output of Step 2."""

    claims: list[ExtractedClaim] = Field(default_factory=list)
    off_topic_note: Optional[str] = None


class ClaimVerdict(BaseModel):
    """Structured evidence-grounded verdict produced by Step 3A (Knowledge Judge)."""

    claim_id: str = Field(default="")
    node_id: str
    verdict: VerdictType
    ref_ids: list[str] = Field(default_factory=list)
    user_quote: str = Field(default="")
    canonical_text: str = Field(default="")
    rationale: str = Field(
        default="",
        description="Concise explanation grounded ONLY in cited references or uncertainty.",
    )
    covered_points: list[str] = Field(default_factory=list)
    missing_points: list[str] = Field(default_factory=list)
    contradicts_claim_id: Optional[str] = None
    contradicts_quote: Optional[str] = None


class JudgmentResult(BaseModel):
    """Structured output of Step 3A."""

    verdicts: list[ClaimVerdict] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Pipeline Step 3B: Session Knowledge Graph & Evidence Trail
# ---------------------------------------------------------------------------


class EvidenceEntry(BaseModel):
    """Immutable audit record tying a verdict back to user input & reference."""

    turn_number: int
    claim_id: str
    node_id: str
    verdict: VerdictType
    user_quote: str
    canonical_text: str
    ref_ids: list[str] = Field(default_factory=list)
    rationale: str
    contradicts_quote: Optional[str] = None


class GraphNodeState(BaseModel):
    """Live mastery/evidence state for one concept node during a session."""

    node_id: str
    label: str
    status: NodeStatus = "unexplored"
    probe_count: int = 0
    covered_points: list[str] = Field(default_factory=list)
    missing_points: list[str] = Field(default_factory=list)
    evidence: list[EvidenceEntry] = Field(default_factory=list)
    last_updated_turn: Optional[int] = None


class ContradictionRecord(BaseModel):
    """Tracks conflicting claims made by the teacher across turns."""

    contradiction_id: str
    node_id: str
    turn_a: int
    quote_a: str
    turn_b: int
    quote_b: str
    explanation: str
    resolved: bool = False


# ---------------------------------------------------------------------------
# Pipeline Step 4: Question Selection (Answer-Blind Plan)
# ---------------------------------------------------------------------------


class QuestionPlan(BaseModel):
    """Selected next probing move passed to Step 5 (never contains ref answers)."""

    should_end: bool = False
    end_reason: Optional[str] = None
    target_node_id: Optional[str] = None
    target_node_label: Optional[str] = None
    strategy: Optional[QuestionStrategy] = None
    focus_hint: str = ""
    contradiction_to_probe: Optional[ContradictionRecord] = None
    reason: str = ""


# ---------------------------------------------------------------------------
# Session & Turn Records
# ---------------------------------------------------------------------------


class ChatTurn(BaseModel):
    """A single turn in a ReverseTutor teaching session."""

    turn_number: int
    role: Literal["teacher", "beginner"]
    text: str
    language: LanguageCode = "en"
    strategy: Optional[QuestionStrategy] = None
    target_node_id: Optional[str] = None
    extracted_claims: list[ExtractedClaim] = Field(default_factory=list)
    verdicts: list[ClaimVerdict] = Field(default_factory=list)
    latency_ms: dict[str, int] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)


class SessionState(BaseModel):
    """Persisted state of one ReverseTutor session."""

    session_id: str
    topic_id: str
    language: LanguageCode = "en"
    turn_count: int = 0
    max_turns: int = 8
    status: Literal["active", "ended"] = "active"
    end_reason: Optional[str] = None
    nodes: dict[str, GraphNodeState] = Field(default_factory=dict)
    contradictions: list[ContradictionRecord] = Field(default_factory=list)
    turns: list[ChatTurn] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


# ---------------------------------------------------------------------------
# Pipeline Step 6: End-of-Session Evidence-Grounded Report
# ---------------------------------------------------------------------------


class ReportItem(BaseModel):
    """One categorized finding in the final assessment."""

    node_id: str
    label: str
    verdict: VerdictType
    summary: str
    user_quotes: list[str] = Field(default_factory=list)
    ref_ids: list[str] = Field(default_factory=list)
    recommended_action: Optional[str] = None


class FinalReport(BaseModel):
    """Concise, evidence-grounded end-of-session assessment report."""

    session_id: str
    topic_id: str
    topic_title: str
    language: LanguageCode = "en"
    overview: str
    strengths: list[ReportItem] = Field(default_factory=list)
    partial_or_gaps: list[ReportItem] = Field(default_factory=list)
    misconceptions: list[ReportItem] = Field(default_factory=list)
    contradictions: list[ContradictionRecord] = Field(default_factory=list)
    uncertain_claims: list[ReportItem] = Field(default_factory=list)
    recommended_revision: list[str] = Field(default_factory=list)
    coverage_summary: dict[str, int] = Field(default_factory=dict)
    evidence_trail: list[EvidenceEntry] = Field(default_factory=list)
    generated_at: str = Field(default_factory=utc_now_iso)
