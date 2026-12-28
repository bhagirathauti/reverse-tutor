"""Phase 6 stretch: Extract reference text from uploaded notes/PDFs via Sarvam Document AI.

Keeps curated JSON topic packs as the primary reliable MVP path while offering
`sarvam-vision-v1` document parsing as an optional reference ingestion helper.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from sarvamai import AsyncSarvamAI

from app.config import settings


async def parse_document_to_markdown(
    *,
    api_key: str,
    file_bytes: bytes,
    filename: str,
    language: str = "en-IN",
    max_wait_s: int = 30,
) -> dict[str, Any]:
    """Submit a PDF/image to Sarvam Doc AI (`parse`) and poll briefly for markdown output."""
    start = time.perf_counter()
    client = AsyncSarvamAI(api_subscription_key=api_key)

    job = await client.doc_ai.parse(
        file=[(filename, file_bytes)],
        model=settings.sarvam_doc_model,
        output_format="md",
        language=language,
    )
    job_id = getattr(job, "job_id", None) or getattr(job, "id", None)
    if not job_id:
        return {
            "status": "submitted",
            "job_id": None,
            "model": settings.sarvam_doc_model,
            "raw": str(job),
            "latency_ms": int((time.perf_counter() - start) * 1000),
        }

    deadline = time.monotonic() + max_wait_s
    last_status = "processing"
    while time.monotonic() < deadline:
        st = await client.doc_ai.get_status(job_id=job_id)
        last_status = str(getattr(st, "status", "processing")).lower()
        if last_status in ("completed", "done", "succeeded"):
            results = await client.doc_ai.get_results(job_id=job_id)
            return {
                "status": "completed",
                "job_id": job_id,
                "model": settings.sarvam_doc_model,
                "results": str(results),
                "latency_ms": int((time.perf_counter() - start) * 1000),
            }
        if last_status in ("failed", "error"):
            return {
                "status": "failed",
                "job_id": job_id,
                "model": settings.sarvam_doc_model,
                "latency_ms": int((time.perf_counter() - start) * 1000),
            }
        await asyncio.sleep(2.0)

    return {
        "status": last_status,
        "job_id": job_id,
        "model": settings.sarvam_doc_model,
        "note": "Document job is still processing. Poll status later with job_id.",
        "latency_ms": int((time.perf_counter() - start) * 1000),
    }
