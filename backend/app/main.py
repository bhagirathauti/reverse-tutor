"""FastAPI backend for ReverseTutor (Phase 2 API)."""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.config import BACKEND_ROOT, settings
from app.pipeline.doc_extractor import parse_document_to_markdown
from app.pipeline.orchestrator import (
    create_session,
    end_session_with_report,
    process_teacher_turn,
)
from app.sarvam_client import SarvamService
from app.schemas import (
    ChatTurn,
    FinalReport,
    LanguageCode,
    QuestionPlan,
    SessionState,
    TopicPack,
)
from app.session_store import SessionStore
from app.topic_loader import get_topic, list_topics

app = FastAPI(
    title="ReverseTutor API",
    description="Evidence-grounded reverse-tutoring backend powered by Sarvam AI.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = SessionStore()


@lru_cache(maxsize=1)
def get_sarvam_service() -> SarvamService:
    return SarvamService()


# ---------------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------------


class CreateSessionRequest(BaseModel):
    topic_id: str
    language: LanguageCode = "en"
    max_turns: Optional[int] = Field(default=None, ge=3, le=20)


class SessionBundleResponse(BaseModel):
    session: SessionState
    topic: TopicPack


class TeacherTurnRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    stt_latency_ms: int = Field(default=0, ge=0)


class TranscribeResponse(BaseModel):
    transcript: str
    detected_language: str
    latency_ms: int
    model: str
    keyterms_used: int


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2400)
    language: LanguageCode = "en"
    speaker: Optional[str] = None


class TTSResponse(BaseModel):
    audio_base64: str
    content_type: str = "audio/mpeg"
    model: str
    latency_ms: int


class TranslateReportRequest(BaseModel):
    target_language: LanguageCode
    report: FinalReport


class TranslateReportResponse(BaseModel):
    report: FinalReport
    latency_ms: int
    model: str


def _infer_audio_codec(filename: str, content_type: str | None) -> Optional[str]:
    lower = f"{filename} {content_type or ''}".lower()
    if "webm" in lower:
        return "webm"
    if "wav" in lower:
        return "wav"
    if "ogg" in lower:
        return "ogg"
    if "opus" in lower:
        return "opus"
    if "mp3" in lower or "mpeg" in lower:
        return "mp3"
    if "mp4" in lower or "m4a" in lower:
        return "m4a"
    if "flac" in lower:
        return "flac"
    return None


class TurnResponse(BaseModel):
    session: SessionState
    plan: QuestionPlan
    beginner_turn: Optional[ChatTurn] = None
    report: Optional[FinalReport] = None
    latency_ms: dict[str, int] = Field(default_factory=dict)


class EndSessionResponse(BaseModel):
    session: SessionState
    report: FinalReport
    latency_ms: int


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "sarvam_configured": settings.has_sarvam_key,
        "models": {
            "llm": settings.sarvam_llm_model,
            "conversation": settings.sarvam_conversation_model,
            "stt": settings.sarvam_stt_model,
            "tts": settings.sarvam_tts_model,
            "translate_formal": settings.sarvam_translate_formal_model,
        },
    }


@app.get("/api/topics", response_model=list[TopicPack])
def get_topics_endpoint() -> list[TopicPack]:
    return list_topics()


@app.post("/api/sessions", response_model=SessionBundleResponse)
def create_session_endpoint(payload: CreateSessionRequest) -> SessionBundleResponse:
    try:
        topic = get_topic(payload.topic_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    session = create_session(
        topic=topic,
        language=payload.language,
        max_turns=payload.max_turns,
    )
    store.save(session)
    return SessionBundleResponse(session=session, topic=topic)


@app.get("/api/sessions/{session_id}", response_model=SessionBundleResponse)
def get_session_endpoint(session_id: str) -> SessionBundleResponse:
    try:
        session = store.load(session_id)
        topic = get_topic(session.topic_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return SessionBundleResponse(session=session, topic=topic)


@app.post("/api/sessions/{session_id}/turn", response_model=TurnResponse)
async def teacher_turn_endpoint(
    session_id: str,
    payload: TeacherTurnRequest,
) -> TurnResponse:
    try:
        session = store.load(session_id)
        topic = get_topic(session.topic_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if session.status == "ended":
        raise HTTPException(status_code=400, detail="Session has already ended.")

    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Explanation text cannot be empty.")

    try:
        service = get_sarvam_service()
        outcome = await process_teacher_turn(
            llm=service,
            session=session,
            topic=topic,
            teacher_text=text,
            stt_latency_ms=payload.stt_latency_ms,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Sarvam pipeline error: {type(exc).__name__}: {exc}",
        ) from exc

    store.save(outcome.session)
    return TurnResponse(
        session=outcome.session,
        plan=outcome.plan,
        beginner_turn=outcome.beginner_turn,
        report=outcome.report,
        latency_ms=outcome.latency_ms,
    )


@app.post("/api/sessions/{session_id}/end", response_model=EndSessionResponse)
async def end_session_endpoint(session_id: str) -> EndSessionResponse:
    try:
        session = store.load(session_id)
        topic = get_topic(session.topic_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    llm = get_sarvam_service() if settings.has_sarvam_key else None
    updated_session, report, report_ms = await end_session_with_report(
        llm=llm,
        session=session,
        topic=topic,
    )
    store.save(updated_session)
    return EndSessionResponse(
        session=updated_session,
        report=report,
        latency_ms=report_ms,
    )


@app.post(
    "/api/sessions/{session_id}/transcribe",
    response_model=TranscribeResponse,
)
async def transcribe_endpoint(
    session_id: str,
    audio: UploadFile = File(...),
) -> TranscribeResponse:
    """Transcribe spoken teacher audio via Saaras v4 with topic keyterm boosting."""
    try:
        session = store.load(session_id)
        topic = get_topic(session.topic_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    audio_bytes = await audio.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

    filename = audio.filename or "recording.webm"
    codec = _infer_audio_codec(filename, audio.content_type)

    try:
        service = get_sarvam_service()
        transcript, detected, latency_ms = await service.transcribe_audio(
            audio_bytes=audio_bytes,
            filename=filename,
            language=session.language,
            keyterms=topic.stt_keyterms,
            input_audio_codec=codec,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Saaras STT error: {type(exc).__name__}: {exc}",
        ) from exc

    return TranscribeResponse(
        transcript=transcript,
        detected_language=detected,
        latency_ms=latency_ms,
        model=settings.sarvam_stt_model,
        keyterms_used=min(len(topic.stt_keyterms), 20),
    )


@app.post("/api/tts", response_model=TTSResponse)
async def tts_endpoint(payload: TTSRequest) -> TTSResponse:
    """Synthesize spoken AI beginner question via Bulbul v4-flash (v3 fallback)."""
    try:
        service = get_sarvam_service()
        audio_b64, model_used, latency_ms = await service.synthesize_speech(
            text=payload.text,
            language=payload.language,
            speaker=payload.speaker,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Bulbul TTS error: {type(exc).__name__}: {exc}",
        ) from exc

    return TTSResponse(
        audio_base64=audio_b64,
        content_type="audio/mpeg",
        model=model_used,
        latency_ms=latency_ms,
    )


@app.post(
    "/api/sessions/{session_id}/translate-report",
    response_model=TranslateReportResponse,
)
async def translate_report_endpoint(
    session_id: str,
    payload: TranslateReportRequest,
) -> TranslateReportResponse:
    """Translate report narrative via sarvam-translate:v1 while keeping quotes/refs intact."""
    if not store.exists(session_id):
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")

    src_lang = payload.report.language
    dst_lang = payload.target_language
    if src_lang == dst_lang:
        return TranslateReportResponse(
            report=payload.report,
            latency_ms=0,
            model=settings.sarvam_translate_formal_model,
        )

    try:
        service = get_sarvam_service()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    translated = payload.report.model_copy(deep=True)
    # Collect strings to translate in parallel batches
    jobs: list[tuple[str, int, str]] = [("overview", 0, translated.overview)]
    for i, text in enumerate(translated.recommended_revision):
        jobs.append(("rev", i, text))
    for i, item in enumerate(translated.strengths):
        jobs.append(("strength", i, item.summary))
    for i, item in enumerate(translated.misconceptions):
        jobs.append(("misconception", i, item.summary))
    for i, item in enumerate(translated.partial_or_gaps):
        jobs.append(("gap", i, item.summary))
    for i, item in enumerate(translated.uncertain_claims):
        jobs.append(("uncertain", i, item.summary))

    async def _do_one(text: str) -> tuple[str, int]:
        try:
            return await service.translate_text(
                text=text,
                source_language=src_lang,
                target_language=dst_lang,
                formal=True,
            )
        except Exception:
            return text, 0

    results = await asyncio.gather(*(_do_one(j[2]) for j in jobs))
    max_ms = 0
    for (kind, idx, _orig), (out_text, ms) in zip(jobs, results):
        max_ms = max(max_ms, ms)
        if kind == "overview":
            translated.overview = out_text
        elif kind == "rev":
            translated.recommended_revision[idx] = out_text
        elif kind == "strength":
            translated.strengths[idx].summary = out_text
        elif kind == "misconception":
            translated.misconceptions[idx].summary = out_text
        elif kind == "gap":
            translated.partial_or_gaps[idx].summary = out_text
        elif kind == "uncertain":
            translated.uncertain_claims[idx].summary = out_text

    translated.language = dst_lang
    return TranslateReportResponse(
        report=translated,
        latency_ms=max_ms,
        model=settings.sarvam_translate_formal_model,
    )


@app.get("/api/demo/replay")
def demo_replay_endpoint() -> dict[str, object]:
    """Return a real pre-recorded session bundle as an offline/venue-Wi-Fi backup demo."""
    replay_path = BACKEND_ROOT / "data" / "demo_replay.json"
    if not replay_path.exists():
        raise HTTPException(
            status_code=404,
            detail="demo_replay.json not found on disk.",
        )
    return json.loads(replay_path.read_text(encoding="utf-8"))


@app.post("/api/topics/extract-doc")
async def extract_doc_endpoint(
    document: UploadFile = File(...),
) -> dict[str, object]:
    """Stretch endpoint: extract markdown reference text from uploaded PDF/notes via Sarvam Doc AI."""
    if not settings.has_sarvam_key:
        raise HTTPException(status_code=503, detail="SARVAM_API_KEY is not configured.")
    raw = await document.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded document is empty.")
    try:
        return await parse_document_to_markdown(
            api_key=settings.sarvam_api_key,
            file_bytes=raw,
            filename=document.filename or "notes.pdf",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Sarvam Doc AI error: {type(exc).__name__}: {exc}",
        ) from exc
