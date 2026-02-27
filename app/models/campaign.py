"""
Modelos: Campañas, copies publicitarios e imágenes generadas.
Capa de Generación Creativa → Agente de Marketing Creativo.
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, ForeignKey, Enum
from sqlalchemy.sql import func
from app.database import Base
import enum


class CampaignStatus(str, enum.Enum):
    DRAFT = "draft"
    REVIEW = "review"
    APPROVED = "approved"
    ACTIVE = "active"
    COMPLETED = "completed"


class Campaign(Base):
    """Plan de Marketing completo generado por el Agente Creativo."""
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("analysis_results.id"), nullable=True)
    title = Column(String(200), nullable=False)
    strategy = Column(Text, nullable=False)                    # Estrategia de marketing
    target_audience = Column(Text, nullable=True)              # Público objetivo
    channels = Column(JSON, nullable=True)                     # Canales sugeridos
    budget_suggestion = Column(Text, nullable=True)
    timeline = Column(JSON, nullable=True)                     # Cronograma
    status = Column(String(20), default=CampaignStatus.DRAFT.value)
    llm_model_used = Column(String(50), nullable=True)         # GPT-4o / Claude 3.5
    prompt_used = Column(Text, nullable=True)                  # Prompt dinámico usado
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class AdCopy(Base):
    """Copy publicitario generado por el Agente Creativo."""
    __tablename__ = "ad_copies"

    id = Column(Integer, primary_key=True, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    headline = Column(String(200), nullable=False)
    body = Column(Text, nullable=False)
    call_to_action = Column(String(200), nullable=True)
    target_platform = Column(String(50), nullable=True)        # instagram, facebook, google
    tone = Column(String(50), nullable=True)                   # profesional, casual, urgente
    variant_label = Column(String(10), nullable=True)          # A, B, C (para A/B testing)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class GeneratedImage(Base):
    """Imágenes generadas por DALL-E 3 / Stable Diffusion."""
    __tablename__ = "generated_images"

    id = Column(Integer, primary_key=True, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id"), nullable=False)
    prompt = Column(Text, nullable=False)                      # Prompt usado para generación
    image_url = Column(Text, nullable=True)                    # URL o path de imagen
    image_data_b64 = Column(Text, nullable=True)               # Base64 si se guarda local
    model_used = Column(String(50), nullable=True)             # dall-e-3, stable-diffusion
    dimensions = Column(String(20), nullable=True)             # 1024x1024
    created_at = Column(DateTime(timezone=True), server_default=func.now())
