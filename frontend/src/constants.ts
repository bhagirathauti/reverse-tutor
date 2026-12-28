import type { NodeStatus, QuestionStrategy } from "./types";

export const STATUS_META: Record<
  NodeStatus,
  { label: string; bg: string; border: string; text: string; dot: string }
> = {
  unexplored: {
    label: "Unexplored",
    bg: "#f8fafc",
    border: "#cbd5e1",
    text: "#475569",
    dot: "#94a3b8",
  },
  supported: {
    label: "Supported",
    bg: "#ecfdf5",
    border: "#10b981",
    text: "#065f46",
    dot: "#10b981",
  },
  partial: {
    label: "Partial",
    bg: "#fffbeb",
    border: "#f59e0b",
    text: "#92400e",
    dot: "#f59e0b",
  },
  misconception: {
    label: "Misconception",
    bg: "#fef2f2",
    border: "#ef4444",
    text: "#991b1b",
    dot: "#ef4444",
  },
  contradicted: {
    label: "Contradicted",
    bg: "#faf5ff",
    border: "#a855f7",
    text: "#6b21a8",
    dot: "#a855f7",
  },
  uncertain: {
    label: "Uncertain",
    bg: "#f1f5f9",
    border: "#64748b",
    text: "#334155",
    dot: "#64748b",
  },
};

export const STRATEGY_META: Record<QuestionStrategy, { label: string; desc: string }> = {
  clarification: {
    label: "Clarification",
    desc: "Asking for exact definition or mechanics",
  },
  causal_reasoning: {
    label: "Causal reasoning",
    desc: "Probing why or how it works",
  },
  counterexample: {
    label: "Counterexample",
    desc: "Testing edge cases and trade-offs",
  },
  practical_application: {
    label: "Practical application",
    desc: "Applying concept to a concrete scenario",
  },
  contradiction_detection: {
    label: "Contradiction check",
    desc: "Resolving two conflicting remarks",
  },
  knowledge_transfer: {
    label: "Knowledge transfer",
    desc: "Transferring idea to another context",
  },
};
