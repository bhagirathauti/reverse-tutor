import { useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  GitCompareArrows,
  HelpCircle,
  Languages,
  Loader2,
  Sparkles,
} from "lucide-react";
import { api } from "../api";
import { STATUS_META } from "../constants";
import type { FinalReport, LanguageCode, TopicPack } from "../types";

interface Props {
  report: FinalReport;
  topic: TopicPack;
  onBackToChat: () => void;
  onNewSession: () => void;
}

function reportToMarkdown(report: FinalReport): string {
  const lines: string[] = [
    `# ReverseTutor Assessment — ${report.topic_title}`,
    "",
    report.overview,
    "",
    `**Coverage counts:** ${Object.entries(report.coverage_summary)
      .map(([k, v]) => `${k}: ${v}`)
      .join(" | ")}`,
    "",
  ];
  if (report.strengths.length) {
    lines.push("## Strengths");
    report.strengths.forEach((s) =>
      lines.push(`- **${s.label}** (${s.ref_ids.join(", ")}): ${s.summary}`)
    );
    lines.push("");
  }
  if (report.misconceptions.length) {
    lines.push("## Misconceptions");
    report.misconceptions.forEach((m) =>
      lines.push(`- **${m.label}** (${m.ref_ids.join(", ")}): ${m.summary}`)
    );
    lines.push("");
  }
  if (report.contradictions.length) {
    lines.push("## Contradictions");
    report.contradictions.forEach((c) =>
      lines.push(
        `- Turn ${c.turn_a} ("${c.quote_a}") vs Turn ${c.turn_b} ("${c.quote_b}") — ${c.explanation}`
      )
    );
    lines.push("");
  }
  if (report.partial_or_gaps.length) {
    lines.push("## Partial / Unexplored");
    report.partial_or_gaps.forEach((g) => lines.push(`- **${g.label}**: ${g.summary}`));
    lines.push("");
  }
  if (report.uncertain_claims.length) {
    lines.push("## Uncertain Claims");
    report.uncertain_claims.forEach((u) => lines.push(`- **${u.label}**: ${u.summary}`));
    lines.push("");
  }
  lines.push("## Recommended Revision");
  report.recommended_revision.forEach((r) => lines.push(`- ${r}`));
  return lines.join("\n");
}

export function AssessmentReport({
  report,
  topic,
  onBackToChat,
  onNewSession,
}: Props) {
  const [copied, setCopied] = useState(false);
  const [trailFilter, setTrailFilter] = useState<string>("all");
  const [translations, setTranslations] = useState<Partial<Record<LanguageCode, FinalReport>>>({
    [report.language]: report,
  });
  const [displayLang, setDisplayLang] = useState<LanguageCode>(report.language);
  const [translating, setTranslating] = useState(false);

  const activeReport = translations[displayLang] ?? report;
  const refMap = new Map(topic.references.map((r) => [r.ref_id, r]));

  const filteredTrail =
    trailFilter === "all"
      ? activeReport.evidence_trail
      : activeReport.evidence_trail.filter((e) => e.verdict === trailFilter);

  const handleSwitchLanguage = async (lang: LanguageCode) => {
    if (lang === displayLang || translating) return;
    if (translations[lang]) {
      setDisplayLang(lang);
      return;
    }
    setTranslating(true);
    try {
      const res = await api.translateReport(report.session_id, report, lang);
      setTranslations((prev) => ({ ...prev, [lang]: res.report }));
      setDisplayLang(lang);
    } catch {
      // leave current language active if translation fails
    } finally {
      setTranslating(false);
    }
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(reportToMarkdown(activeReport));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard denial
    }
  };

  return (
    <div className="report-overlay">
      <div className="report-card">
        <div className="report-top">
          <div>
            <div className="report-eyebrow">
              <Sparkles size={14} /> Evidence-grounded session assessment
            </div>
            <h1>{activeReport.topic_title}</h1>
            <p className="report-overview">{activeReport.overview}</p>
          </div>
          <div className="report-actions">
            <div className="report-lang-switch" title="Translate report via Sarvam Translate">
              <Languages size={14} />
              {(["en", "hi", "mr"] as LanguageCode[]).map((code) => (
                <button
                  key={code}
                  className={`lang-switch-btn ${displayLang === code ? "active" : ""}`}
                  onClick={() => void handleSwitchLanguage(code)}
                  disabled={translating}
                >
                  {code.toUpperCase()}
                </button>
              ))}
              {translating && <Loader2 size={13} className="spin" />}
            </div>
            <button className="btn secondary" onClick={handleCopy}>
              {copied ? <ClipboardCheck size={15} /> : <Copy size={15} />}
              {copied ? "Copied!" : "Copy Markdown"}
            </button>
            <button className="btn secondary" onClick={onBackToChat}>
              <ArrowLeft size={15} /> Inspect graph
            </button>
            <button className="btn primary" onClick={onNewSession}>
              New session
            </button>
          </div>
        </div>

        <div className="coverage-strip">
          {(
            [
              ["supported", "Supported"],
              ["partial", "Partial"],
              ["misconception", "Misconceptions"],
              ["contradicted", "Contradictions"],
              ["uncertain", "Uncertain"],
              ["unexplored", "Unexplored"],
            ] as const
          ).map(([key, label]) => {
            const meta = STATUS_META[key];
            const val = activeReport.coverage_summary[key] ?? 0;
            return (
              <div
                key={key}
                className="coverage-tile"
                style={{ borderColor: meta.border, backgroundColor: meta.bg }}
              >
                <span className="coverage-value" style={{ color: meta.text }}>
                  {val}
                </span>
                <span className="coverage-label">{label}</span>
              </div>
            );
          })}
        </div>

        <div className="report-grid">
          <section className="report-section">
            <h2>
              <CheckCircle2 size={17} color="#059669" /> Strengths ({activeReport.strengths.length})
            </h2>
            {activeReport.strengths.length === 0 ? (
              <p className="muted-note">No concept reached full evidence support yet.</p>
            ) : (
              activeReport.strengths.map((item) => (
                <div key={item.node_id} className="finding-card supported">
                  <div className="finding-head">
                    <strong>{item.label}</strong>
                    <div className="ref-chip-row">
                      {item.ref_ids.map((rid) => (
                        <span key={rid} className="ref-chip" title={refMap.get(rid)?.title}>
                          {rid}
                        </span>
                      ))}
                    </div>
                  </div>
                  <p>{item.summary}</p>
                  {item.user_quotes.map((q, i) => (
                    <blockquote key={i}>“{q}”</blockquote>
                  ))}
                </div>
              ))
            )}
          </section>

          <section className="report-section">
            <h2>
              <AlertTriangle size={17} color="#dc2626" /> Misconceptions (
              {activeReport.misconceptions.length})
            </h2>
            {activeReport.misconceptions.length === 0 ? (
              <p className="muted-note">No factual misconceptions flagged.</p>
            ) : (
              activeReport.misconceptions.map((item) => (
                <div key={item.node_id} className="finding-card misconception">
                  <div className="finding-head">
                    <strong>{item.label}</strong>
                    <div className="ref-chip-row">
                      {item.ref_ids.map((rid) => (
                        <span key={rid} className="ref-chip" title={refMap.get(rid)?.title}>
                          {rid}
                        </span>
                      ))}
                    </div>
                  </div>
                  <p>{item.summary}</p>
                  {item.user_quotes.map((q, i) => (
                    <blockquote key={i}>“{q}”</blockquote>
                  ))}
                </div>
              ))
            )}
          </section>
        </div>

        {activeReport.contradictions.length > 0 && (
          <section className="report-section">
            <h2>
              <GitCompareArrows size={17} color="#7e22ce" /> Contradictions (
              {activeReport.contradictions.length})
            </h2>
            {activeReport.contradictions.map((c) => (
              <div key={c.contradiction_id} className="finding-card contradicted">
                <div className="contra-compare">
                  <div>
                    <span className="mono-small">Turn {c.turn_a}</span>
                    <blockquote>“{c.quote_a}”</blockquote>
                  </div>
                  <div>
                    <span className="mono-small">Turn {c.turn_b}</span>
                    <blockquote>“{c.quote_b}”</blockquote>
                  </div>
                </div>
                <p>
                  <strong>{c.resolved ? "Resolved:" : "Open:"}</strong> {c.explanation}
                </p>
              </div>
            ))}
          </section>
        )}

        <div className="report-grid">
          <section className="report-section">
            <h2>
              <HelpCircle size={17} color="#d97706" /> Partial & Unexplored (
              {activeReport.partial_or_gaps.length})
            </h2>
            {activeReport.partial_or_gaps.map((item) => (
              <div key={item.node_id} className="finding-card partial">
                <div className="finding-head">
                  <strong>{item.label}</strong>
                  <div className="ref-chip-row">
                    {item.ref_ids.map((rid) => (
                      <span key={rid} className="ref-chip">
                        {rid}
                      </span>
                    ))}
                  </div>
                </div>
                <p>{item.summary}</p>
              </div>
            ))}
          </section>

          <section className="report-section">
            <h2>Recommended Revision</h2>
            <div className="revision-box">
              <ol>
                {activeReport.recommended_revision.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ol>
            </div>
            {activeReport.uncertain_claims.length > 0 && (
              <div className="uncertain-wrap">
                <h3>Uncertain claims (no invented score)</h3>
                {activeReport.uncertain_claims.map((u) => (
                  <div key={u.node_id} className="finding-card uncertain">
                    <strong>{u.label}</strong>
                    <p>{u.summary}</p>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        <section className="report-section">
          <div className="trail-header">
            <h2>Full Evidence Trail ({filteredTrail.length})</h2>
            <div className="filter-pills">
              {["all", "supported", "partial", "misconception", "contradicted", "uncertain"].map(
                (f) => (
                  <button
                    key={f}
                    className={`filter-pill ${trailFilter === f ? "active" : ""}`}
                    onClick={() => setTrailFilter(f)}
                  >
                    {f}
                  </button>
                )
              )}
            </div>
          </div>
          {filteredTrail.length === 0 ? (
            <p className="muted-note">No evidence entries match this filter.</p>
          ) : (
            <div className="trail-table-wrap">
              <table className="trail-table">
                <thead>
                  <tr>
                    <th>Turn</th>
                    <th>Concept</th>
                    <th>Teacher Quote</th>
                    <th>Verdict</th>
                    <th>Reference</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredTrail.map((entry, idx) => {
                    const meta = STATUS_META[entry.verdict];
                    return (
                      <tr key={`${entry.claim_id}-${idx}`}>
                        <td className="mono-small">T{entry.turn_number}</td>
                        <td>{entry.node_id}</td>
                        <td>“{entry.user_quote}”</td>
                        <td>
                          <span
                            className="verdict-chip"
                            style={{
                              backgroundColor: meta.bg,
                              color: meta.text,
                              borderColor: meta.border,
                            }}
                          >
                            {entry.verdict}
                          </span>
                        </td>
                        <td>
                          {entry.ref_ids.length ? (
                            entry.ref_ids.map((r) => (
                              <span key={r} className="ref-chip">
                                {r}
                              </span>
                            ))
                          ) : (
                            <span className="muted-note">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
