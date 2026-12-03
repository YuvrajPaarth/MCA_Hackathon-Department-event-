"""Central configuration for Alliance University Intelligence (YANTRIX 2026)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration loaded safely from environment."""

    app_title: str = "ALLIANCE UNIVERSITY INTELLIGENCE"
    app_subtitle: str = "Autonomous University Intelligence System"
    hackathon_badge: str = "YANTRIX 2026 – THE AGENTIC AI CHALLENGE"
    tagline: str = "Imagine. Engineer. Autonomize."

    base_dir: Path = BASE_DIR
    db_path: Path = Path(os.getenv("DB_PATH", str(BASE_DIR / "university_intelligence.db")))
    assets_dir: Path = BASE_DIR / "assets"
    campus_image_path: Path = BASE_DIR / "assets" / "campus.webp"
    logo_image_path: Path = BASE_DIR / "assets" / "alliance_logo.webp"
    log_dir: Path = BASE_DIR / "logs"
    log_file: Path = BASE_DIR / "logs" / "app.log"

    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    groq_fallback_model: str = os.getenv("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
    grok_model: str = os.getenv("GROK_MODEL", "grok-4.7")
    xai_base_url: str = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1")
    sql_timeout_seconds: float = float(os.getenv("SQL_TIMEOUT_SECONDS", "5.0"))
    max_query_rows: int = int(os.getenv("MAX_QUERY_ROWS", "500"))
    max_history_turns: int = int(os.getenv("MAX_HISTORY_TURNS", "8"))

    allowed_tables: tuple[str, ...] = (
        "students",
        "courses",
        "enrollments",
        "assessments",
        "attendance",
        "fee_payments",
    )

    @property
    def groq_api_key(self) -> str:
        """Return Groq API key without caching it in logs or reprs."""
        return os.getenv("GROQ_API_KEY", "").strip()

    @property
    def has_groq_key(self) -> bool:
        """Whether a non-empty Groq API key is configured."""
        key = self.groq_api_key
        return bool(key and not key.lower().startswith("your_"))

    @property
    def grok_api_key(self) -> str:
        """Return the xAI Grok API key without caching it in logs or reprs."""
        return (os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY") or "").strip()

    @property
    def has_grok_key(self) -> bool:
        """Whether a non-placeholder xAI Grok API key is configured."""
        key = self.grok_api_key
        return bool(key and not key.lower().startswith("your_"))

    @property
    def llm_provider(self) -> str | None:
        """Return the configured provider, preferring Grok when both keys exist."""
        if self.has_grok_key:
            return "Grok (xAI)"
        if self.has_groq_key:
            return "Groq LLM"
        return None

    @property
    def has_llm_provider(self) -> bool:
        """Whether an optional remote LLM provider is configured."""
        return self.llm_provider is not None


CONFIG = AppConfig()


def setup_logging() -> logging.Logger:
    """Configure application file + stream logging without exposing secrets."""
    CONFIG.log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("alliance_intelligence")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(CONFIG.log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    return logger


logger = setup_logging()
