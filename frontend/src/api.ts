import type {
  EndSessionResponse,
  FinalReport,
  HealthResponse,
  LanguageCode,
  QuestionPlan,
  SessionBundleResponse,
  SessionState,
  TopicPack,
  TranscribeResponse,
  TranslateReportResponse,
  TTSResponse,
  TurnResponse,
} from "./types";

export interface DemoReplayBundle {
  session: SessionState;
  topic: TopicPack;
  report: FinalReport;
  last_plan: QuestionPlan | null;
  last_latency_ms: Record<string, number>;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body.detail) message = body.detail;
    } catch {
      // ignore parse failure
    }
    throw new Error(message);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () => requestJson<HealthResponse>("/api/health"),
  topics: () => requestJson<TopicPack[]>("/api/topics"),
  createSession: (topic_id: string, language: LanguageCode, max_turns?: number) =>
    requestJson<SessionBundleResponse>("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ topic_id, language, max_turns }),
    }),
  getSession: (sessionId: string) =>
    requestJson<SessionBundleResponse>(`/api/sessions/${sessionId}`),
  sendTurn: (sessionId: string, text: string, stt_latency_ms = 0) =>
    requestJson<TurnResponse>(`/api/sessions/${sessionId}/turn`, {
      method: "POST",
      body: JSON.stringify({ text, stt_latency_ms }),
    }),
  endSession: (sessionId: string) =>
    requestJson<EndSessionResponse>(`/api/sessions/${sessionId}/end`, {
      method: "POST",
    }),
  transcribeAudio: async (sessionId: string, blob: Blob, filename = "recording.webm") => {
    const form = new FormData();
    form.append("audio", blob, filename);
    const resp = await fetch(`/api/sessions/${sessionId}/transcribe`, {
      method: "POST",
      body: form,
    });
    if (!resp.ok) {
      let message = `Transcription failed (${resp.status})`;
      try {
        const body = (await resp.json()) as { detail?: string };
        if (body.detail) message = body.detail;
      } catch {
        // ignore parse failure
      }
      throw new Error(message);
    }
    return (await resp.json()) as TranscribeResponse;
  },
  synthesizeSpeech: (text: string, language: LanguageCode, speaker?: string) =>
    requestJson<TTSResponse>("/api/tts", {
      method: "POST",
      body: JSON.stringify({ text, language, speaker }),
    }),
  translateReport: (
    sessionId: string,
    report: FinalReport,
    target_language: LanguageCode
  ) =>
    requestJson<TranslateReportResponse>(
      `/api/sessions/${sessionId}/translate-report`,
      {
        method: "POST",
        body: JSON.stringify({ report, target_language }),
      }
    ),
  demoReplay: () => requestJson<DemoReplayBundle>("/api/demo/replay"),
};
