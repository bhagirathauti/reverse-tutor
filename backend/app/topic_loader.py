"""Loads and validates curated TopicPack definitions from disk."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.config import TOPICS_DIR
from app.schemas import TopicPack


@lru_cache(maxsize=16)
def load_all_topics(topics_dir: Path = TOPICS_DIR) -> dict[str, TopicPack]:
    topics: dict[str, TopicPack] = {}
    for path in sorted(topics_dir.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        pack = TopicPack.model_validate(raw)
        topics[pack.topic_id] = pack
    return topics


def list_topics(topics_dir: Path = TOPICS_DIR) -> list[TopicPack]:
    return list(load_all_topics(topics_dir).values())


def get_topic(topic_id: str, topics_dir: Path = TOPICS_DIR) -> TopicPack:
    topics = load_all_topics(topics_dir)
    if topic_id not in topics:
        available = ", ".join(sorted(topics.keys()))
        raise KeyError(f"Unknown topic_id '{topic_id}'. Available: {available}")
    return topics[topic_id]
