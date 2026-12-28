"""Simple JSON file persistence for ReverseTutor sessions (easy to inspect & replay)."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import SESSIONS_DIR
from app.schemas import SessionState, utc_now_iso


class SessionStore:
    def __init__(self, base_dir: Path = SESSIONS_DIR) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        safe_id = "".join(c for c in session_id if c.isalnum() or c in ("-", "_"))
        if not safe_id:
            raise ValueError("Invalid session_id")
        return self.base_dir / f"{safe_id}.json"

    def save(self, session: SessionState) -> None:
        session.updated_at = utc_now_iso()
        target = self._path(session.session_id)
        target.write_text(session.model_dump_json(indent=2), encoding="utf-8")

    def load(self, session_id: str) -> SessionState:
        target = self._path(session_id)
        if not target.exists():
            raise KeyError(f"Session '{session_id}' not found.")
        return SessionState.model_validate(json.loads(target.read_text(encoding="utf-8")))

    def exists(self, session_id: str) -> bool:
        return self._path(session_id).exists()
