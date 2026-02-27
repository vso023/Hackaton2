"""
Schemas Pydantic – Capa de Recolección (Input).
Validación de encuestas de satisfacción del Chatbot Consumidor.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ── Request ──────────────────────────────────────────────
class SurveyCreate(BaseModel):
    customer_id: Optional[str] = None
    channel: str = Field(default="chatbot", examples=["chatbot", "web", "email"])
    raw_text: str = Field(..., min_length=1, description="Respuesta cruda del cliente")
    language: str = Field(default="es", max_length=10)
    metadata_extra: Optional[dict] = None


class SurveyBatchCreate(BaseModel):
    """Envío masivo de respuestas (e.g. importar CSV)."""
    responses: list[SurveyCreate]


# ── Response ─────────────────────────────────────────────
class SurveyOut(BaseModel):
    id: int
    customer_id: Optional[str] = None
    channel: str
    raw_text: str
    processed_text: Optional[str] = None
    sentiment_score: Optional[float] = None
    extracted_terms: Optional[list[str]] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class NLPProcessingResult(BaseModel):
    survey_id: int
    processed_text: str
    sentiment_score: float
    extracted_terms: list[str]
    frequent_terms: dict[str, int]
