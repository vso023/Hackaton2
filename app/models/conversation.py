"""
Modelos: Conversaciones del Chatbot Estratégico (Kelsier).
Capa de Interfaz de Decisión → Owner Chatbot.
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, ForeignKey
from sqlalchemy.sql import func
from app.database import Base


class Conversation(Base):
    """Sesión de conversación entre el dueño (Kelsier) y el chatbot estratégico."""
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(String(100), nullable=True)              # ID del dueño del negocio
    title = Column(String(200), nullable=True)
    context_summary = Column(Text, nullable=True)              # Resumen del contexto
    referenced_campaign_ids = Column(JSON, nullable=True)      # Campañas discutidas
    referenced_analysis_ids = Column(JSON, nullable=True)      # Análisis discutidos
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class Message(Base):
    """Mensaje individual dentro de una conversación estratégica."""
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    role = Column(String(20), nullable=False)                  # user, assistant, system
    content = Column(Text, nullable=False)
    tokens_used = Column(Integer, nullable=True)
    model_used = Column(String(50), nullable=True)
    metadata_extra = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
