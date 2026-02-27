"""
Configuración central del sistema Marketing-Insight Loop.
Gestiona variables de entorno y settings globales.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import Optional


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────
    APP_NAME: str = "Marketing-Insight Loop API"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    # ── Base de Datos ────────────────────────────────────
    DATABASE_URL: str = "sqlite:///./marketing_insight.db"

    # ── LLM External Services ────────────────────────────
    GEMINI_API_KEY: Optional[str] = None
    OPENAI_API_KEY: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None

    # ── Generación de Imágenes ───────────────────────────
    STABILITY_API_KEY: Optional[str] = None

    # ── ERP / CRM ────────────────────────────────────────
    ERP_BASE_URL: Optional[str] = None
    ERP_API_KEY: Optional[str] = None
    CRM_BASE_URL: Optional[str] = None
    CRM_API_KEY: Optional[str] = None
    # ── Telegram Bots ───────────────────────────────────
    TELEGRAM_CUSTOMER_BOT_TOKEN: Optional[str] = None   # Bot para clientes (encuestas)
    TELEGRAM_OWNER_BOT_TOKEN: Optional[str] = None       # Bot Kelsier (dueño)
    TELEGRAM_OWNER_CHAT_IDS: list[str] = []              # Chat IDs autorizados del dueño
    # ── NLP ──────────────────────────────────────────────
    NLP_MODEL: str = "es_core_news_sm"
    MIN_FREQUENCY_THRESHOLD: int = 3

    # ── CORS ─────────────────────────────────────────────
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:5173"]

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


@lru_cache()
def get_settings() -> Settings:
    return Settings()
