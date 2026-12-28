"""Async wrapper around the official Sarvam AI SDK (sarvamai).

Provides:
- structured JSON LLM calls (sarvam-105b) with fence stripping & 1x retry
- low-latency conversational generation (sarvam-105b-conversations)
- STT with Saaras v4 (codemix mode + domain keyterm boosting)
- TTS with Bulbul v4-flash (with Bulbul v3 fallback & persona mapping)
- Translation with Sarvam Translate / Mayura
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, BinaryIO, Optional, Protocol, TypeVar

from pydantic import BaseModel, ValidationError
from sarvamai import AsyncSarvamAI

from app.config import settings
from app.schemas import LanguageCode

T = TypeVar("T", bound=BaseModel)

SARVAM_LANG_MAP: dict[LanguageCode, str] = {
    "en": "en-IN",
    "hi": "hi-IN",
    "mr": "mr-IN",
}

# Verified persona voice IDs from sarvamai 0.1.52 SDK for bulbul:v4-flash
BULBUL_V4_SPEAKERS: dict[LanguageCode, str] = {
    "en": "simran_en_edtech_bot",
    "hi": "ritu_hi_edtech_bot",
    "mr": "ishita_mr_conversational",
}

BULBUL_V3_FALLBACK_SPEAKERS: dict[LanguageCode, str] = {
    "en": "simran",
    "hi": "ritu",
    "mr": "ishita",
}

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def extract_json_payload(raw_text: str) -> str:
    """Strip markdown fences or surrounding chatter and isolate a JSON object/array."""
    text = raw_text.strip()
    match = _JSON_BLOCK_RE.search(text)
    if match:
        text = match.group(1).strip()
    if text.startswith("{") or text.startswith("["):
        return text
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        return text[first_brace : last_brace + 1]
    return text


class LLMClientProtocol(Protocol):
    """Minimal protocol so pipeline steps & eval tests can swap in fake clients."""

    async def chat_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        model: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        reasoning_effort: Optional[str] = "low",
    ) -> tuple[T, int]: ...

    async def chat_text(
        self,
        *,
        messages: list[dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.6,
        max_tokens: int = 256,
        reasoning_effort: Optional[str] = None,
    ) -> tuple[str, int]: ...


class SarvamService:
    """Concrete async service wrapping AsyncSarvamAI."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        key = api_key if api_key is not None else settings.sarvam_api_key
        if not key:
            raise RuntimeError(
                "SARVAM_API_KEY is not configured. Copy .env.example to .env and set your key."
            )
        self._client = AsyncSarvamAI(api_subscription_key=key)

    async def chat_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        model: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: int = 2048,
        reasoning_effort: Optional[str] = "low",
    ) -> tuple[T, int]:
        """Call Sarvam LLM and validate strict Pydantic JSON output with 1 retry."""
        chosen_model = model or settings.sarvam_llm_model
        schema_json = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    f"{system_prompt}\n\n"
                    "Respond with ONLY a valid JSON object matching this JSON Schema "
                    "(no markdown fences, no commentary):\n"
                    f"{schema_json}"
                ),
            },
            {"role": "user", "content": user_prompt},
        ]

        # sarvam-105b spends tokens on reasoning_content; ensure headroom for final JSON
        effective_max_tokens = max(max_tokens, 2048) if chosen_model == "sarvam-105b" else max_tokens
        kwargs: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
            "response_format": {"type": "json_object"},
        }
        if reasoning_effort in ("low", "medium", "high"):
            kwargs["reasoning_effort"] = reasoning_effort

        start = time.perf_counter()
        last_err: Optional[Exception] = None
        for attempt in range(2):
            kwargs["messages"] = messages
            resp = await self._client.chat.completions(**kwargs)
            content = (resp.choices[0].message.content or "").strip()
            try:
                payload = extract_json_payload(content)
                parsed = response_model.model_validate_json(payload)
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                return parsed, elapsed_ms
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_err = exc
                if attempt == 0:
                    messages.append({"role": "assistant", "content": content})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "That output failed JSON schema validation with error:\n"
                                f"{exc}\n"
                                "Return ONLY the corrected valid JSON object."
                            ),
                        }
                    )
        raise ValueError(f"Failed to parse {response_model.__name__}: {last_err}")

    async def chat_text(
        self,
        *,
        messages: list[dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.6,
        max_tokens: int = 256,
        reasoning_effort: Optional[str] = None,
    ) -> tuple[str, int]:
        """Low-latency conversational completion (defaults to sarvam-105b-conversations)."""
        chosen_model = model or settings.sarvam_conversation_model
        kwargs: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if reasoning_effort in ("low", "medium", "high"):
            kwargs["reasoning_effort"] = reasoning_effort
        start = time.perf_counter()
        resp = await self._client.chat.completions(**kwargs)
        content = (resp.choices[0].message.content or "").strip()
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return content, elapsed_ms

    async def transcribe_audio(
        self,
        *,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        language: LanguageCode = "en",
        keyterms: Optional[list[str]] = None,
        input_audio_codec: Optional[str] = None,
    ) -> tuple[str, str, int]:
        """Transcribe audio using Saaras v4 (codemix mode + domain keyterms).

        Returns: (transcript, detected_language_code, latency_ms)
        """
        start = time.perf_counter()
        kwargs: dict[str, Any] = {
            "file": (filename, audio_bytes),
            "model": settings.sarvam_stt_model,
            "mode": "codemix",
            "language_code": SARVAM_LANG_MAP.get(language, "unknown"),
        }
        if keyterms:
            kwargs["keyterms"] = keyterms[:20]
        if input_audio_codec:
            kwargs["input_audio_codec"] = input_audio_codec

        resp = await self._client.speech_to_text.transcribe(**kwargs)
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        transcript = (getattr(resp, "transcript", "") or "").strip()
        detected = getattr(resp, "language_code", None) or SARVAM_LANG_MAP.get(language, "en-IN")
        return transcript, detected, elapsed_ms

    async def synthesize_speech(
        self,
        *,
        text: str,
        language: LanguageCode = "en",
        speaker: Optional[str] = None,
    ) -> tuple[str, str, int]:
        """Synthesize spoken question using Bulbul v4-flash (with v3 fallback).

        Returns: (base64_audio_mp3, model_used, latency_ms)
        """
        start = time.perf_counter()
        lang_code = SARVAM_LANG_MAP.get(language, "en-IN")
        clipped = text.strip()[:2400]

        try:
            resp = await self._client.text_to_speech.convert(
                text=clipped,
                language_code=lang_code,
                speaker=speaker or BULBUL_V4_SPEAKERS[language],
                model=settings.sarvam_tts_model,
                output_audio_codec="mp3",
            )
            audio_b64 = resp.audios[0]
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return audio_b64, settings.sarvam_tts_model, elapsed_ms
        except Exception:
            resp = await self._client.text_to_speech.convert(
                text=clipped,
                language_code=lang_code,
                speaker=BULBUL_V3_FALLBACK_SPEAKERS[language],
                model=settings.sarvam_tts_fallback_model,
                output_audio_codec="mp3",
            )
            audio_b64 = resp.audios[0]
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return audio_b64, settings.sarvam_tts_fallback_model, elapsed_ms

    async def translate_text(
        self,
        *,
        text: str,
        source_language: LanguageCode,
        target_language: LanguageCode,
        formal: bool = True,
    ) -> tuple[str, int]:
        """Translate text via sarvam-translate:v1 (formal) or mayura:v1 (conversational)."""
        if source_language == target_language or not text.strip():
            return text, 0
        start = time.perf_counter()
        model = (
            settings.sarvam_translate_formal_model
            if formal
            else settings.sarvam_translate_conv_model
        )
        mode = "formal" if formal else "code-mixed"
        resp = await self._client.text.translate(
            input=text.strip(),
            source_language_code=SARVAM_LANG_MAP[source_language],
            target_language_code=SARVAM_LANG_MAP[target_language],
            model=model,
            mode=mode,
        )
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return (getattr(resp, "translated_text", text) or text).strip(), elapsed_ms
