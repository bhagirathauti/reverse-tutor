import { BookOpen, CheckCircle2, CircleAlert, Quote } from "lucide-react";
import { STATUS_META } from "../constants";
import type { ConceptNode, GraphNodeState, ReferenceSnippet } from "../types";

interface Props {
  concept: ConceptNode;
  state: GraphNodeState | undefined;
  references: ReferenceSnippet[];
  maxProbes: number;
}

export function NodeInspector({ concept, state, references, maxProbes }: Props) {
  const status = state?.status ?? "unexplored";
  const meta = STATUS_META[status];
  const nodeRefs = references.filter((r) => concept.ref_ids.includes(r.ref_id));

  return (
    <div className="node-inspector">
      <div className="inspector-header">
        <div>
          <span
            className="status-pill"
            style={{
              backgroundColor: meta.bg,
              borderColor: meta.border,
              color: meta.text,
            }}
          >
            <span className="status-dot" style={{ backgroundColor: meta.dot }} />
            {meta.label}
          </span>
          <h3 className="inspector-title">{concept.label}</h3>
        </div>
        <span className="mono-badge">
          probes {state?.probe_count ?? 0}/{maxProbes}
        </span>
      </div>

      <p className="inspector-desc">{concept.short_description}</p>

      {state && state.evidence.length > 0 ? (
        <div className="inspector-section">
          <div className="section-label">
            <Quote size={13} /> Evidence trail ({state.evidence.length})
          </div>
          <div className="evidence-list">
            {state.evidence.map((ev, idx) => {
              const evMeta = STATUS_META[ev.verdict];
              return (
                <div key={`${ev.claim_id}-${idx}`} className="evidence-mini-card">
                  <div className="evidence-mini-top">
                    <span className="mono-small">Turn {ev.turn_number}</span>
                    <span
                      className="verdict-chip"
                      style={{
                        backgroundColor: evMeta.bg,
                        color: evMeta.text,
                        borderColor: evMeta.border,
                      }}
                    >
                      {ev.verdict}
                    </span>
                  </div>
                  <p className="evidence-quote">“{ev.user_quote}”</p>
                  <p className="evidence-rationale">{ev.rationale}</p>
                  {ev.ref_ids.length > 0 && (
                    <div className="ref-chip-row">
                      {ev.ref_ids.map((rid) => (
                        <span key={rid} className="ref-chip">
                          {rid}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="inspector-empty">
          No teacher evidence captured for this concept yet.
        </div>
      )}

      {state && state.covered_points.length > 0 && (
        <div className="inspector-section">
          <div className="section-label good">
            <CheckCircle2 size={13} /> Covered
          </div>
          <ul className="compact-list">
            {state.covered_points.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      )}

      {state && state.missing_points.length > 0 && (
        <div className="inspector-section">
          <div className="section-label warn">
            <CircleAlert size={13} /> Still to cover
          </div>
          <ul className="compact-list muted">
            {state.missing_points.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="inspector-section">
        <div className="section-label">
          <BookOpen size={13} /> Curated reference
        </div>
        {nodeRefs.map((ref) => (
          <details key={ref.ref_id} className="ref-accordion">
            <summary>
              <span className="ref-chip">{ref.ref_id}</span>
              <span>{ref.title}</span>
            </summary>
            <p className="ref-text">{ref.text}</p>
            <p className="ref-source">{ref.source}</p>
          </details>
        ))}
      </div>
    </div>
  );
}
