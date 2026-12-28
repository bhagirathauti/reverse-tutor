"""Phase 0 verification script:
1. Validates all curated topic JSON packs against TopicPack Pydantic schema.
2. Checks backend config and runs a live Sarvam AI smoke test if SARVAM_API_KEY is set.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import TOPICS_DIR, settings
from app.schemas import TopicPack


def validate_topics() -> list[TopicPack]:
    topic_files = sorted(TOPICS_DIR.glob("*.json"))
    if not topic_files:
        raise RuntimeError(f"No topic JSON files found in {TOPICS_DIR}")

    packs: list[TopicPack] = []
    for path in topic_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        pack = TopicPack.model_validate(data)
        packs.append(pack)
        print(
            f"[OK] Topic '{pack.topic_id}': "
            f"{len(pack.concepts)} concepts, {len(pack.references)} references, "
            f"{len(pack.stt_keyterms)} STT keyterms"
        )
    return packs


def run_live_sarvam_smoke_test() -> None:
    if not settings.has_sarvam_key:
        print("[SKIP] Live Sarvam API smoke test (SARVAM_API_KEY not set in environment/.env).")
        print("       Copy .env.example -> .env and set SARVAM_API_KEY to verify live calls.")
        return

    try:
        from sarvamai import SarvamAI
    except ImportError:
        print("[WARN] 'sarvamai' package not installed yet. Run: pip install -r requirements.txt")
        return

    client = SarvamAI(api_subscription_key=settings.sarvam_api_key)

    for label, model_id, max_tok, reffort in [
        ("LLM (Judge/Extractor)", settings.sarvam_llm_model, 256, "low"),
        ("Conversation (Beginner)", settings.sarvam_conversation_model, 64, None),
    ]:
        try:
            kwargs = {
                "model": model_id,
                "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
                "max_tokens": max_tok,
                "temperature": 0.0,
            }
            if reffort is not None:
                kwargs["reasoning_effort"] = reffort
            resp = client.chat.completions(**kwargs)
            content = (resp.choices[0].message.content or "").strip()
            print(f"[OK] {label} [{model_id}] -> {content!r}")
        except Exception as exc:
            print(f"[FAIL] {label} [{model_id}] -> {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    print("=== ReverseTutor Phase 0 Smoke Test ===")
    validate_topics()
    run_live_sarvam_smoke_test()
