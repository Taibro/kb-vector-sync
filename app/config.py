"""Load runtime configuration from environment variables (.env locally, -e/secrets in Docker)."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class Config:
    """Immutable configuration for scraping, chunking, and OpenAI Vector Store sync."""

    api_key: str
    model: str
    vector_store_name: str
    vector_store_id: str
    base_url: str
    locale: str
    out_dir: str
    artifacts_dir: str
    max_articles: int
    chunk_max_tokens: int
    chunk_overlap_tokens: int
    workers: int
    dry_run: bool

    @property
    def chunking_strategy(self) -> dict:
        return {
            "type": "static",
            "static": {
                "max_chunk_size_tokens": self.chunk_max_tokens,
                "chunk_overlap_tokens": self.chunk_overlap_tokens,
            },
        }

    @property
    def chunk_tag(self) -> str:
        # Included in content hash so changing chunking params triggers re-indexing.
        return f"static-{self.chunk_max_tokens}-{self.chunk_overlap_tokens}"


def load_config() -> Config:
    """Load and validate configuration from environment variables."""
    cfg = Config(
        api_key=os.getenv("API_KEY") or os.getenv("OPENAI_API_KEY", ""),
        model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        vector_store_name=os.getenv("VECTOR_STORE_NAME", "optibot-support-docs"),
        vector_store_id=os.getenv("VECTOR_STORE_ID", "").strip(),
        base_url=(os.getenv("SUPPORT_BASE_URL") or "https://support.optisigns.com").rstrip("/"),
        locale=os.getenv("SUPPORT_LOCALE", "en-us"),
        out_dir=os.getenv("OUT_DIR", "data/articles"),
        artifacts_dir=os.getenv("ARTIFACTS_DIR", "artifacts"),
        max_articles=int(os.getenv("MAX_ARTICLES", "0")),
        chunk_max_tokens=int(os.getenv("CHUNK_MAX_TOKENS", "800")),
        chunk_overlap_tokens=int(os.getenv("CHUNK_OVERLAP_TOKENS", "200")),
        workers=int(os.getenv("UPLOAD_WORKERS", "4")),
        dry_run=_bool("DRY_RUN"),
    )
    if cfg.chunk_overlap_tokens * 2 > cfg.chunk_max_tokens:
        raise ValueError("chunk_overlap_tokens must not exceed half of chunk_max_tokens (OpenAI limit)")
    if not cfg.dry_run and not cfg.api_key:
        raise ValueError("Missing API_KEY (or OPENAI_API_KEY)")
    return cfg
