import { useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpenCheck,
  Bot,
  ChevronRight,
  Eye,
  Flag,
  GraduationCap,
  Loader2,
  Mic,
  Plus,
  Send,
  Sparkles,
  Square,
  User,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { api } from "./api";
import { AssessmentReport } from "./components/AssessmentReport";
import { ConceptGraph } from "./components/ConceptGraph";
import { NodeInspector } from "./components/NodeInspector";
import { STATUS_META, STRATEGY_META } from "./constants";
import { useVoiceRecorder } from "./hooks/useVoiceRecorder";
import type {
  FinalReport,
  HealthResponse,
  LanguageCode,
  QuestionPlan,
  SessionState,
  TopicPack,
} from "./types";

const LANGUAGES: { code: LanguageCode; label: string; hint: string }[] = [
  { code: "en", label: "English", hint: "EN" },
  { code: "hi", label: "हिन्दी / Hinglish", hint: "HI" },
  { code: "mr", label: "मराठी / MR-EN", hint: "MR" },
];

const STARTER_EXAMPLES: Record<string, Record<LanguageCode, string>> = {
  database_indexing: {
    en: "An index helps a database retrieve records faster without scanning the entire table.",
    hi: "Database index ek lookup structure hai jo full table scan kiye bina records fast dhoondhne mein help karta hai.",
    mr: "Database index mule purna table scan na karta records fast shodhta yetat.",
  },
  http_caching: {
    en: "HTTP caching stores responses in a browser or CDN so repeated requests don't hit the origin server.",
    hi: "HTTP caching response ko browser ya CDN mein store karta hai taaki bar-bar origin server ko call na karna pade.",
    mr: "HTTP caching response browser kinva CDN madhe save karte, mhanun parat origin server la request karavi lagat nahi.",
  },
};

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [topics, setTopics] = useState<TopicPack[]>([]);
  const [selectedTopicId, setSelectedTopicId] = useState<string>("database_indexing");
  const [language, setLanguage] = useState<LanguageCode>("en");

  const [session, setSession] = useState<SessionState | null>(null);
  const [activeTopic, setActiveTopic] = useState<TopicPack | null>(null);
  const [lastPlan, setLastPlan] = useState<QuestionPlan | null>(null);
  const [lastLatency, setLastLatency] = useState<Record<string, number> | null>(null);
  const [report, setReport] = useState<FinalReport | null>(null);
  const [showReport, setShowReport] = useState(false);

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [judgeLens, setJudgeLens] = useState(true);
  const [voiceReplyEnabled, setVoiceReplyEnabled] = useState(true);
  const [autoSendVoice, setAutoSendVoice] = useState(false);
  const [draft, setDraft] = useState("");
  const [pendingSttMeta, setPendingSttMeta] = useState<{
    detected_language: string;
    latency_ms: number;
    keyterms_used: number;
  } | null>(null);
  const [playingTurnKey, setPlayingTurnKey] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const endOfChatRef = useRef<HTMLDivElement | null>(null);
  const audioCacheRef = useRef<Map<string, string>>(new Map());
  const activeAudioRef = useRef<HTMLAudioElement | null>(null);
  const recorder = useVoiceRecorder();

  useEffect(() => {
    Promise.all([api.health(), api.topics()])
      .then(([h, t]) => {
        setHealth(h);
        setTopics(t);
        if (t.length > 0 && !t.some((x) => x.topic_id === "database_indexing")) {
          setSelectedTopicId(t[0].topic_id);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Backend unavailable"));
  }, []);

  useEffect(() => {
    endOfChatRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [session?.turns.length, busy]);

  const currentTopic = useMemo(() => {
    if (activeTopic) return activeTopic;
    return topics.find((t) => t.topic_id === selectedTopicId) ?? null;
  }, [activeTopic, topics, selectedTopicId]);

  const selectedConcept = useMemo(() => {
    if (!currentTopic) return null;
    if (selectedNodeId) {
      return currentTopic.concepts.find((c) => c.node_id === selectedNodeId) ?? null;
    }
    return currentTopic.concepts[0] ?? null;
  }, [currentTopic, selectedNodeId]);

  const handleStartSession = async (topicId = selectedTopicId, lang = language) => {
    setError(null);
    setBusy("Starting session...");
    try {
      const bundle = await api.createSession(topicId, lang);
      setSession(bundle.session);
      setActiveTopic(bundle.topic);
      setLastPlan(null);
      setLastLatency(null);
      setReport(null);
      setShowReport(false);
      setDraft("");
      setSelectedNodeId(bundle.topic.concepts[0]?.node_id ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start session");
    } finally {
      setBusy(null);
    }
  };

  useEffect(() => {
    if (recorder.micError) setError(recorder.micError);
  }, [recorder.micError]);

  useEffect(() => {
    return () => {
      activeAudioRef.current?.pause();
    };
  }, []);

  const playBeginnerAudio = async (
    turnKey: string,
    text: string,
    lang: LanguageCode
  ) => {
    // Toggle off if already playing this bubble
    if (playingTurnKey === turnKey) {
      activeAudioRef.current?.pause();
      setPlayingTurnKey(null);
      return;
    }

    activeAudioRef.current?.pause();
    setPlayingTurnKey(turnKey);

    try {
      let dataUrl = audioCacheRef.current.get(turnKey);
      if (!dataUrl) {
        const res = await api.synthesizeSpeech(text, lang);
        dataUrl = `data:${res.content_type};base64,${res.audio_base64}`;
        audioCacheRef.current.set(turnKey, dataUrl);
      }
      const audio = new Audio(dataUrl);
      activeAudioRef.current = audio;
      audio.onended = () => setPlayingTurnKey((cur) => (cur === turnKey ? null : cur));
      audio.onerror = () => setPlayingTurnKey((cur) => (cur === turnKey ? null : cur));
      await audio.play();
    } catch {
      // Browser autoplay block or transient TTS failure—keep text UI seamless
      setPlayingTurnKey((cur) => (cur === turnKey ? null : cur));
    }
  };

  const handleSendTurn = async (overrideText?: string, sttLatencyMs = 0) => {
    const text = (overrideText ?? draft).trim();
    if (!text || busy || !session || session.status === "ended") return;
    setError(null);
    setBusy("Extracting claims, judging evidence & preparing next question...");
    setDraft("");
    setPendingSttMeta(null);
    try {
      const res = await api.sendTurn(session.session_id, text, sttLatencyMs);
      setSession(res.session);
      setLastPlan(res.plan);
      setLastLatency(res.latency_ms);
      if (res.plan.target_node_id) {
        setSelectedNodeId(res.plan.target_node_id);
      }
      if (res.beginner_turn && voiceReplyEnabled) {
        const key = `${res.beginner_turn.turn_number}-beginner`;
        void playBeginnerAudio(key, res.beginner_turn.text, res.beginner_turn.language);
      }
      if (res.report) {
        setReport(res.report);
        setShowReport(true);
      }
    } catch (err) {
      setDraft(text);
      setError(err instanceof Error ? err.message : "Failed to process turn");
    } finally {
      setBusy(null);
    }
  };

  const handleToggleMic = async () => {
    if (!session || session.status === "ended" || busy) return;
    setError(null);
    if (!recorder.isRecording) {
      activeAudioRef.current?.pause();
      setPlayingTurnKey(null);
      await recorder.startRecording();
      return;
    }

    const clip = await recorder.stopRecording();
    if (!clip) return;

    setBusy("Transcribing with Saaras v4 (code-mixed + keyterms)...");
    try {
      const res = await api.transcribeAudio(session.session_id, clip.blob, clip.filename);
      if (!res.transcript.trim()) {
        setError("No speech detected. Try speaking closer to the mic or type below.");
        return;
      }
      setBusy(null);
      if (autoSendVoice) {
        await handleSendTurn(res.transcript, res.latency_ms);
      } else {
        setDraft(res.transcript);
        setPendingSttMeta({
          detected_language: res.detected_language,
          latency_ms: res.latency_ms,
          keyterms_used: res.keyterms_used,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transcription failed");
    } finally {
      setBusy(null);
    }
  };

  const handleEndSession = async () => {
    if (!session || busy) return;
    if (report) {
      setShowReport(true);
      return;
    }
    setError(null);
    setBusy("Synthesizing evidence-grounded report...");
    try {
      const res = await api.endSession(session.session_id);
      setSession(res.session);
      setReport(res.report);
      setShowReport(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to end session");
    } finally {
      setBusy(null);
    }
  };

  const handleLoadBackupDemo = async () => {
    setError(null);
    setBusy("Loading pre-recorded backup demo...");
    try {
      const replay = await api.demoReplay();
      setSession(replay.session);
      setActiveTopic(replay.topic);
      setLastPlan(replay.last_plan);
      setLastLatency(replay.last_latency_ms);
      setReport(replay.report);
      setShowReport(false);
      setSelectedNodeId(
        replay.last_plan?.target_node_id ?? replay.topic.concepts[0]?.node_id ?? null
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load backup demo");
    } finally {
      setBusy(null);
    }
  };

  const handleReset = () => {
    activeAudioRef.current?.pause();
    recorder.cancelRecording();
    audioCacheRef.current.clear();
    setPlayingTurnKey(null);
    setPendingSttMeta(null);
    setSession(null);
    setActiveTopic(null);
    setLastPlan(null);
    setLastLatency(null);
    setReport(null);
    setShowReport(false);
    setSelectedNodeId(null);
    setDraft("");
    setError(null);
  };

  const starterText = currentTopic
    ? STARTER_EXAMPLES[currentTopic.topic_id]?.[session?.language ?? language] ?? ""
    : "";

  const progressPct = session
    ? Math.min(100, Math.round((session.turn_count / session.max_turns) * 100))
    : 0;

  return (
    <div className="app-shell">
      {/* Top Bar */}
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">
            <GraduationCap size={20} />
          </div>
          <div>
            <div className="brand-name">ReverseTutor</div>
            <div className="brand-tag">The AI that learns from you.</div>
          </div>
        </div>

        <div className="topbar-center">
          {health && (
            <span className={`api-badge ${health.sarvam_configured ? "ok" : "warn"}`}>
              <span className="api-dot" />
              {health.sarvam_configured
                ? `Sarvam Live · ${health.models.llm}`
                : "API key missing"}
            </span>
          )}
          {session && currentTopic && (
            <span className="session-pill">
              {currentTopic.title} · {session.language.toUpperCase()} · Turn{" "}
              {session.turn_count}/{session.max_turns}
            </span>
          )}
        </div>

        <div className="topbar-actions">
          <button
            className={`btn ghost ${voiceReplyEnabled ? "active-toggle" : ""}`}
            onClick={() => {
              if (voiceReplyEnabled) {
                activeAudioRef.current?.pause();
                setPlayingTurnKey(null);
              }
              setVoiceReplyEnabled((v) => !v);
            }}
            title="Auto-play AI beginner questions with Bulbul v4-flash TTS"
          >
            {voiceReplyEnabled ? <Volume2 size={15} /> : <VolumeX size={15} />}
            Voice
          </button>
          <button
            className={`btn ghost ${judgeLens ? "active-toggle" : ""}`}
            onClick={() => setJudgeLens((v) => !v)}
            title="Show questioning strategy, verdicts & latency breakdown"
          >
            <Eye size={15} /> Judge Lens
          </button>
          {session && (
            <>
              <button className="btn secondary" onClick={handleReset} disabled={!!busy}>
                <Plus size={15} /> New
              </button>
              <button className="btn primary" onClick={handleEndSession} disabled={!!busy}>
                <Flag size={15} /> {report ? "View Report" : "End & Assess"}
              </button>
            </>
          )}
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <span>{error}</span>
          <button onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      {/* Main Workspace */}
      <main className="workspace">
        {/* Left Control Rail */}
        <aside className="left-rail">
          <div className="rail-card">
            <div className="rail-heading">1. Topic pack</div>
            <div className="topic-list">
              {topics.map((t) => {
                const isSelected = (activeTopic?.topic_id ?? selectedTopicId) === t.topic_id;
                return (
                  <button
                    key={t.topic_id}
                    className={`topic-option ${isSelected ? "selected" : ""}`}
                    onClick={() => {
                      if (!session) setSelectedTopicId(t.topic_id);
                    }}
                    disabled={!!session && !isSelected}
                  >
                    <div className="topic-option-head">
                      <span>{t.title}</span>
                      <span className="mono-small">{t.concepts.length} nodes</span>
                    </div>
                    <p>{t.description}</p>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="rail-card">
            <div className="rail-heading">2. Teaching language</div>
            <div className="lang-grid">
              {LANGUAGES.map((l) => {
                const active = (session?.language ?? language) === l.code;
                return (
                  <button
                    key={l.code}
                    className={`lang-btn ${active ? "selected" : ""}`}
                    onClick={() => !session && setLanguage(l.code)}
                    disabled={!!session && !active}
                  >
                    <span className="lang-code">{l.hint}</span>
                    <span>{l.label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {!session ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <button
                className="btn primary start-btn"
                onClick={() => handleStartSession()}
                disabled={!!busy || !currentTopic}
              >
                {busy ? <Loader2 size={16} className="spin" /> : <Sparkles size={16} />}
                Start teaching session
                <ChevronRight size={16} />
              </button>
              <button
                className="btn secondary start-btn"
                onClick={() => void handleLoadBackupDemo()}
                disabled={!!busy}
                title="Load a real pre-recorded session if Wi-Fi/API is unavailable"
              >
                Load backup demo
              </button>
            </div>
          ) : (
            <div className="rail-card">
              <div className="rail-heading">Session progress</div>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${progressPct}%` }} />
              </div>
              <div className="progress-meta">
                <span>
                  {session.turn_count} of {session.max_turns} turns
                </span>
                <span>{session.status === "ended" ? "Ended" : "Active"}</span>
              </div>
              {judgeLens && lastLatency && (
                <div className="latency-box">
                  <div className="latency-title">Last turn latency</div>
                  <div className="latency-grid">
                    {Object.entries(lastLatency).map(([k, v]) => (
                      <span key={k} className="mono-chip">
                        {k}: {v}ms
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="rail-card legend-card">
            <div className="rail-heading">Graph legend</div>
            <div className="legend-grid">
              {(
                [
                  "unexplored",
                  "supported",
                  "partial",
                  "misconception",
                  "contradicted",
                  "uncertain",
                ] as const
              ).map((k) => (
                <div key={k} className="legend-item">
                  <span
                    className="status-dot"
                    style={{ backgroundColor: STATUS_META[k].dot }}
                  />
                  <span>{STATUS_META[k].label}</span>
                </div>
              ))}
            </div>
          </div>
        </aside>

        {/* Center Chat Stream */}
        <section className="chat-pane">
          {!session ? (
            <div className="welcome-panel">
              <div className="welcome-badge">
                <BookOpenCheck size={16} /> Human = Teacher · AI = Curious Beginner
              </div>
              <h2>Teach a concept in your own words.</h2>
              <p>
                ReverseTutor flips the usual tutor flow. Explain{" "}
                <strong>{currentTopic?.title ?? "a topic"}</strong> naturally—the AI beginner
                asks adaptive follow-up questions without leaking answers, while an
                evidence-grounded judge updates the live concept graph on the right.
              </p>
              <div className="welcome-steps">
                <div>
                  <span className="step-num">1</span>
                  <span>Explain the topic freely in English, Hindi, or Marathi.</span>
                </div>
                <div>
                  <span className="step-num">2</span>
                  <span>Face targeted probes across 6 cross-questioning strategies.</span>
                </div>
                <div>
                  <span className="step-num">3</span>
                  <span>Review your evidence-backed report with exact quotes & citations.</span>
                </div>
              </div>
              <button
                className="btn primary large"
                onClick={() => handleStartSession()}
                disabled={!!busy || !currentTopic}
              >
                {busy ? <Loader2 size={17} className="spin" /> : <Sparkles size={17} />}
                Begin teaching {currentTopic?.title}
              </button>
            </div>
          ) : (
            <>
              <div className="chat-scroll">
                {session.turns.length === 0 && (
                  <div className="empty-turn-card">
                    <div className="empty-turn-title">
                      Ready when you are — start teaching {currentTopic?.title}.
                    </div>
                    <p>
                      Give a brief opening explanation in your own words. You can even test a
                      misconception or contradiction later to watch the graph react live.
                    </p>
                    {starterText && (
                      <button className="starter-chip" onClick={() => setDraft(starterText)}>
                        Try starter: “{starterText}”
                      </button>
                    )}
                  </div>
                )}

                {session.turns.map((turn, idx) => {
                  const isTeacher = turn.role === "teacher";
                  const stratMeta = turn.strategy ? STRATEGY_META[turn.strategy] : null;
                  return (
                    <div
                      key={`${turn.turn_number}-${turn.role}-${idx}`}
                      className={`chat-row ${isTeacher ? "teacher" : "beginner"}`}
                    >
                      <div className="avatar">
                        {isTeacher ? <User size={16} /> : <Bot size={16} />}
                      </div>
                      <div className="bubble-wrap">
                        <div className="bubble-meta">
                          <strong>{isTeacher ? "You (Teacher)" : "AI Beginner"}</strong>
                          <span className="mono-small">Turn {turn.turn_number}</span>
                          {!isTeacher && judgeLens && stratMeta && (
                            <span className="strategy-badge" title={stratMeta.desc}>
                              {stratMeta.label}
                            </span>
                          )}
                          {!isTeacher && judgeLens && turn.target_node_id && (
                            <span className="target-badge">{turn.target_node_id}</span>
                          )}
                          {!isTeacher && (
                            <button
                              className={`audio-replay-btn ${
                                playingTurnKey === `${turn.turn_number}-beginner`
                                  ? "playing"
                                  : ""
                              }`}
                              onClick={() =>
                                void playBeginnerAudio(
                                  `${turn.turn_number}-beginner`,
                                  turn.text,
                                  turn.language
                                )
                              }
                              title="Play spoken question (Bulbul v4-flash)"
                            >
                              {playingTurnKey === `${turn.turn_number}-beginner` ? (
                                <Square size={11} />
                              ) : (
                                <Volume2 size={12} />
                              )}
                              {playingTurnKey === `${turn.turn_number}-beginner`
                                ? "Stop"
                                : "Listen"}
                            </button>
                          )}
                        </div>
                        <div className={`bubble ${isTeacher ? "teacher" : "beginner"}`}>
                          {turn.text}
                        </div>
                        {isTeacher && judgeLens && turn.verdicts.length > 0 && (
                          <div className="turn-verdicts">
                            {turn.verdicts.map((v, vIdx) => {
                              const vm = STATUS_META[v.verdict];
                              return (
                                <button
                                  key={`${v.claim_id}-${vIdx}`}
                                  className="inline-verdict"
                                  style={{
                                    backgroundColor: vm.bg,
                                    borderColor: vm.border,
                                    color: vm.text,
                                  }}
                                  onClick={() => setSelectedNodeId(v.node_id)}
                                  title={v.rationale}
                                >
                                  <span
                                    className="status-dot"
                                    style={{ backgroundColor: vm.dot }}
                                  />
                                  <span>{v.node_id}</span>
                                  <strong>{v.verdict}</strong>
                                  {v.ref_ids.map((rid) => (
                                    <span key={rid} className="inline-ref">
                                      {rid}
                                    </span>
                                  ))}
                                </button>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}

                {busy && (
                  <div className="thinking-row">
                    <Loader2 size={16} className="spin" />
                    <span>{busy}</span>
                  </div>
                )}
                <div ref={endOfChatRef} />
              </div>

              <div className="composer-bar">
                {session.status === "ended" ? (
                  <div className="ended-strip">
                    <span>
                      Session ended ({session.end_reason?.replace(/_/g, " ") ?? "complete"}).
                    </span>
                    <button className="btn primary" onClick={() => setShowReport(true)}>
                      Open Assessment Report
                    </button>
                  </div>
                ) : (
                  <div className="composer-stack">
                    {pendingSttMeta && (
                      <div className="stt-confirm-banner">
                        <span>
                          Transcribed with <strong>Saaras v4</strong> (
                          {pendingSttMeta.detected_language}, {pendingSttMeta.latency_ms}ms,{" "}
                          {pendingSttMeta.keyterms_used} keyterms) — review/edit below or send.
                        </span>
                        <button
                          className="stt-clear-btn"
                          onClick={() => setPendingSttMeta(null)}
                          title="Dismiss badge"
                        >
                          <X size={13} />
                        </button>
                      </div>
                    )}
                    <div className="composer-inner">
                      <button
                        className={`btn mic-btn ${recorder.isRecording ? "recording" : ""}`}
                        onClick={() => void handleToggleMic()}
                        disabled={!!busy}
                        title={
                          recorder.isRecording
                            ? "Stop recording & transcribe"
                            : "Speak explanation (Saaras v4)"
                        }
                      >
                        {recorder.isRecording ? <Square size={16} /> : <Mic size={18} />}
                      </button>
                      <textarea
                        value={draft}
                        onChange={(e) => setDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !e.shiftKey) {
                            e.preventDefault();
                            void handleSendTurn(undefined, pendingSttMeta?.latency_ms ?? 0);
                          }
                        }}
                        placeholder={
                          recorder.isRecording
                            ? `Listening... ${recorder.elapsedSec}s (click Stop to transcribe)`
                            : `Type or click mic to explain ${currentTopic?.title ?? "the concept"}...`
                        }
                        rows={2}
                        disabled={!!busy || recorder.isRecording}
                      />
                      <button
                        className="btn primary send-btn"
                        onClick={() =>
                          void handleSendTurn(undefined, pendingSttMeta?.latency_ms ?? 0)
                        }
                        disabled={!!busy || recorder.isRecording || !draft.trim()}
                        title="Send explanation"
                      >
                        <Send size={16} />
                      </button>
                    </div>
                    <div className="composer-subbar">
                      <label className="autosend-toggle">
                        <input
                          type="checkbox"
                          checked={autoSendVoice}
                          onChange={(e) => setAutoSendVoice(e.target.checked)}
                        />
                        Auto-send voice transcript
                      </label>
                      <span className="mono-small">
                        {recorder.isRecording
                          ? `REC ${recorder.elapsedSec}s`
                          : "Saaras v4 · Bulbul v4-flash"}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </section>

        {/* Right Live Knowledge Graph Rail */}
        <aside className="graph-rail">
          <div className="graph-panel-head">
            <div>
              <h2>Live Concept Graph</h2>
              <p>Click any node to inspect quotes & cited references.</p>
            </div>
            {session && (
              <span className="mono-badge">
                {
                  Object.values(session.nodes).filter((n) => n.status === "supported").length
                }
                /{Object.keys(session.nodes).length} supported
              </span>
            )}
          </div>

          {currentTopic && (
            <ConceptGraph
              topic={currentTopic}
              nodeStates={session?.nodes ?? {}}
              selectedNodeId={selectedConcept?.node_id ?? null}
              activeTargetNodeId={lastPlan?.target_node_id ?? null}
              onSelectNode={(id) => setSelectedNodeId(id)}
            />
          )}

          {currentTopic && selectedConcept && (
            <NodeInspector
              concept={selectedConcept}
              state={session?.nodes[selectedConcept.node_id]}
              references={currentTopic.references}
              maxProbes={currentTopic.max_probes_per_node}
            />
          )}
        </aside>
      </main>

      {showReport && report && currentTopic && (
        <AssessmentReport
          report={report}
          topic={currentTopic}
          onBackToChat={() => setShowReport(false)}
          onNewSession={handleReset}
        />
      )}
    </div>
  );
}
