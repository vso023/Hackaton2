"""
Schemas Pydantic – Capa de Interfaz de Decisión.
Chatbot Estratégico (Interfaz de Kelsier) → Owner Chatbot.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ── Conversation ─────────────────────────────────────────
class ConversationCreate(BaseModel):
    owner_id: Optional[str] = None
    title: Optional[str] = None
    initial_message: str = Field(..., description="Primer mensaje del dueño del negocio")


class ConversationOut(BaseModel):
    id: int
    owner_id: Optional[str] = None
    title: Optional[str] = None
    context_summary: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Message ──────────────────────────────────────────────
class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1)
    include_campaign_context: Optional[int] = Field(
        default=None, description="ID de campaña a incluir como contexto"
    )
    include_analysis_context: Optional[int] = Field(
        default=None, description="ID de análisis a incluir como contexto"
    )


class MessageOut(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    model_used: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatResponse(BaseModel):
    """Respuesta del chatbot estratégico."""
    user_message: MessageOut
    assistant_message: MessageOut
    referenced_data: Optional[dict] = None
