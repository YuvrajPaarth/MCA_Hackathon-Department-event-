"""Central configuration for Alliance University Intelligence (YANTRIX 2026)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _streamlit_secret(name: str, default: str = "") -> str:
    """Read a deployment secret without requiring Streamlit secrets locally."""
    # Avoid touching ``st.secrets`` on a normal local checkout. Streamlit emits
    # a visible exception when no secrets.toml exists, which can prevent the
    # app from completing its first render.
    secret_paths = (
        BASE_DIR / ".streamlit" / "secrets.toml",
        Path.home() / ".streamlit" / "secrets.toml",
    )
    if not any(path.exists() for path in secret_paths):
        return default
    try:
        import streamlit as st

        value = st.secrets.get(name)
    except Exception:
        # Outside Streamlit (CLI/tests), st.secrets may not be configured.
        return default
    return default if value in (None, "") else str(value)


def _runtime_value(name: str, default: str = "") -> str:
    """Prefer environment variables, then fall back to Streamlit Cloud secrets."""
    value = os.getenv(name)
    return value if value not in (None, "") else _streamlit_secret(name, default)


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration loaded safely from environment."""

    app_title: str = "ALLIANCE UNIVERSITY INTELLIGENCE"
    app_subtitle: str = "Autonomous University Intelligence System"
    hackathon_badge: str = "YANTRIX 2026 – THE AGENTIC AI CHALLENGE"
    tagline: str = "Imagine. Engineer. Autonomize."

    base_dir: Path = BASE_DIR
    db_path: Path = Path(_runtime_value("DB_PATH", str(BASE_DIR / "university_intelligence.db")))
    assets_dir: Path = BASE_DIR / "assets"
    campus_image_path: Path = BASE_DIR / "assets" / "campus.webp"
    logo_image_path: Path = BASE_DIR / "assets" / "alliance_logo.webp"
    log_dir: Path = BASE_DIR / "logs"
    log_file: Path = BASE_DIR / "logs" / "app.log"

    groq_model: str = _runtime_value("GROQ_MODEL", "llama-3.3-70b-versatile")
    groq_fallback_model: str = _runtime_value("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
    grok_model: str = _runtime_value("GROK_MODEL", "grok-4.7")
    xai_base_url: str = _runtime_value("XAI_BASE_URL", "https://api.x.ai/v1")
    sql_timeout_seconds: float = float(_runtime_value("SQL_TIMEOUT_SECONDS", "5.0"))
    max_query_rows: int = int(_runtime_value("MAX_QUERY_ROWS", "500"))
    max_history_turns: int = int(_runtime_value("MAX_HISTORY_TURNS", "8"))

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
        return _runtime_value("GROQ_API_KEY").strip()

    @property
    def has_groq_key(self) -> bool:
        """Whether a non-empty Groq API key is configured."""
        key = self.groq_api_key
        return bool(key and not key.lower().startswith("your_"))

    @property
    def grok_api_key(self) -> str:
        """Return the xAI Grok API key without caching it in logs or reprs."""
        return (_runtime_value("XAI_API_KEY") or _runtime_value("GROK_API_KEY")).strip()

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
