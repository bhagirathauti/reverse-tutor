export type LanguageCode = "en" | "hi" | "mr";

export type VerdictType =
  | "supported"
  | "partial"
  | "misconception"
  | "contradicted"
  | "uncertain";

export type NodeStatus =
  | "unexplored"
  | "partial"
  | "supported"
  | "misconception"
  | "contradicted"
  | "uncertain";

export type QuestionStrategy =
  | "clarification"
  | "causal_reasoning"
  | "counterexample"
  | "practical_application"
  | "contradiction_detection"
  | "knowledge_transfer";

export interface ReferenceSnippet {
  ref_id: string;
  title: string;
  text: string;
  source: string;
}

export interface ConceptNode {
  node_id: string;
  label: string;
  short_description: string;
  prerequisites: string[];
  expected_points: string[];
  common_misconceptions: string[];
  ref_ids: string[];
  priority: number;
  preferred_strategies: QuestionStrategy[];
  probe_focus_hint: string;
}

export interface TopicPack {
  topic_id: string;
  title: string;
  description: string;
  default_language: LanguageCode;
  stt_keyterms: string[];
  references: ReferenceSnippet[];
  concepts: ConceptNode[];
  max_turns: number;
  max_probes_per_node: number;
  application_scenario: string | null;
}

export interface ExtractedClaim {
  claim_id: string;
  canonical_text: string;
  original_quote: string;
  target_node_ids: string[];
  language_detected: string;
}

export interface ClaimVerdict {
  claim_id: string;
  node_id: string;
  verdict: VerdictType;
  ref_ids: string[];
  user_quote: string;
  canonical_text: string;
  rationale: string;
  covered_points: string[];
  missing_points: string[];
  contradicts_claim_id: string | null;
  contradicts_quote: string | null;
}

export interface EvidenceEntry {
  turn_number: number;
  claim_id: string;
  node_id: string;
  verdict: VerdictType;
  user_quote: string;
  canonical_text: string;
  ref_ids: string[];
  rationale: string;
  contradicts_quote: string | null;
}

export interface GraphNodeState {
  node_id: string;
  label: string;
  status: NodeStatus;
  probe_count: number;
  covered_points: string[];
  missing_points: string[];
  evidence: EvidenceEntry[];
  last_updated_turn: number | null;
}

export interface ContradictionRecord {
  contradiction_id: string;
  node_id: string;
  turn_a: number;
  quote_a: string;
  turn_b: number;
  quote_b: string;
  explanation: string;
  resolved: boolean;
}

export interface QuestionPlan {
  should_end: boolean;
  end_reason: string | null;
  target_node_id: string | null;
  target_node_label: string | null;
  strategy: QuestionStrategy | null;
  focus_hint: string;
  contradiction_to_probe: ContradictionRecord | null;
  reason: string;
}

export interface ChatTurn {
  turn_number: number;
  role: "teacher" | "beginner";
  text: string;
  language: LanguageCode;
  strategy: QuestionStrategy | null;
  target_node_id: string | null;
  extracted_claims: ExtractedClaim[];
  verdicts: ClaimVerdict[];
  latency_ms: Record<string, number>;
  created_at: string;
}

export interface SessionState {
  session_id: string;
  topic_id: string;
  language: LanguageCode;
  turn_count: number;
  max_turns: number;
  status: "active" | "ended";
  end_reason: string | null;
  nodes: Record<string, GraphNodeState>;
  contradictions: ContradictionRecord[];
  turns: ChatTurn[];
  created_at: string;
  updated_at: string;
}

export interface ReportItem {
  node_id: string;
  label: string;
  verdict: VerdictType;
  summary: string;
  user_quotes: string[];
  ref_ids: string[];
  recommended_action: string | null;
}

export interface FinalReport {
  session_id: string;
  topic_id: string;
  topic_title: string;
  language: LanguageCode;
  overview: string;
  strengths: ReportItem[];
  partial_or_gaps: ReportItem[];
  misconceptions: ReportItem[];
  contradictions: ContradictionRecord[];
  uncertain_claims: ReportItem[];
  recommended_revision: string[];
  coverage_summary: Record<string, number>;
  evidence_trail: EvidenceEntry[];
  generated_at: string;
}

export interface HealthResponse {
  status: string;
  sarvam_configured: boolean;
  models: Record<string, string>;
}

export interface SessionBundleResponse {
  session: SessionState;
  topic: TopicPack;
}

export interface TurnResponse {
  session: SessionState;
  plan: QuestionPlan;
  beginner_turn: ChatTurn | null;
  report: FinalReport | null;
  latency_ms: Record<string, number>;
}

export interface EndSessionResponse {
  session: SessionState;
  report: FinalReport;
  latency_ms: number;
}

export interface TranscribeResponse {
  transcript: string;
  detected_language: string;
  latency_ms: number;
  model: string;
  keyterms_used: number;
}

export interface TTSResponse {
  audio_base64: string;
  content_type: string;
  model: string;
  latency_ms: number;
}

export interface TranslateReportResponse {
  report: FinalReport;
  latency_ms: number;
  model: string;
}
