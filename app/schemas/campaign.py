"""
Schemas Pydantic – Capa de Generación Creativa.
Agente de Marketing Creativo (LLM Orchestrator): campañas, copies, imágenes.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ── Campaign ─────────────────────────────────────────────
class CampaignCreate(BaseModel):
    analysis_id: Optional[int] = Field(
        default=None, description="Análisis del que derivar la campaña"
    )
    title: str = Field(..., max_length=200)
    additional_context: Optional[str] = Field(
        default=None, description="Contexto adicional para el generador de prompts dinámicos"
    )
    target_audience: Optional[str] = None
    channels: Optional[list[str]] = Field(
        default=None, examples=[["instagram", "facebook", "google_ads"]]
    )
    tone: Optional[str] = Field(default=None, examples=["profesional", "casual", "juvenil"])


class CampaignOut(BaseModel):
    id: int
    analysis_id: Optional[int] = None
    title: str
    strategy: str
    target_audience: Optional[str] = None
    channels: Optional[list[str]] = None
    status: str
    llm_model_used: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CampaignStatusUpdate(BaseModel):
    status: str = Field(..., examples=["draft", "review", "approved", "active", "completed"])


# ── Ad Copy ──────────────────────────────────────────────
class AdCopyCreate(BaseModel):
    campaign_id: int
    target_platform: Optional[str] = Field(default=None, examples=["instagram", "facebook"])
    tone: Optional[str] = Field(default="profesional")
    num_variants: int = Field(default=1, ge=1, le=5, description="Número de variantes A/B")


class AdCopyOut(BaseModel):
    id: int
    campaign_id: int
    headline: str
    body: str
    call_to_action: Optional[str] = None
    target_platform: Optional[str] = None
    tone: Optional[str] = None
    variant_label: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Image Generation ─────────────────────────────────────
class ImageGenerateRequest(BaseModel):
    campaign_id: int
    prompt_override: Optional[str] = Field(
        default=None, description="Prompt personalizado; si vacío se genera automáticamente"
    )
    model: str = Field(default="dall-e-3", examples=["dall-e-3", "stable-diffusion"])
    dimensions: str = Field(default="1024x1024")
    num_images: int = Field(default=1, ge=1, le=4)


class ImageOut(BaseModel):
    id: int
    campaign_id: int
    prompt: str
    image_url: Optional[str] = None
    model_used: Optional[str] = None
    dimensions: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}
