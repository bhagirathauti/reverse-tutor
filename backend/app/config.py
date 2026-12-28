"""Configuration and Sarvam AI model IDs for ReverseTutor."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
TOPICS_DIR = BACKEND_ROOT / "data" / "topics"
SESSIONS_DIR = BACKEND_ROOT / "data" / "sessions"


class Settings(BaseSettings):
    """Application settings loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai/v2"

    # Verified Sarvam AI model IDs
    sarvam_llm_model: str = "sarvam-105b"
    sarvam_conversation_model: str = "sarvam-105b-conversations"
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = "bulbul:v4-flash"
    sarvam_tts_fallback_model: str = "bulbul:v3"
    sarvam_translate_formal_model: str = "sarvam-translate:v1"
    sarvam_translate_conv_model: str = "mayura:v1"
    sarvam_doc_model: str = "sarvam-vision-v1"

    app_env: str = "development"
    max_turns_default: int = 8
    max_probes_per_node: int = 2
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def has_sarvam_key(self) -> bool:
        return bool(self.sarvam_api_key and self.sarvam_api_key.strip())


settings = Settings()
