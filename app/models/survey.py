"""
Modelo: Respuestas de encuestas de satisfacción.
Capa de Recolección (Input) → Chatbot Consumidor.
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, Float, JSON
from sqlalchemy.sql import func
from app.database import Base


class SurveyResponse(Base):
    __tablename__ = "survey_responses"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(String(100), nullable=True, index=True)
    channel = Column(String(50), default="chatbot")          # chatbot, web, email
    raw_text = Column(Text, nullable=False)                   # Respuesta cruda del cliente
    processed_text = Column(Text, nullable=True)              # Texto limpio post-NLP
    language = Column(String(10), default="es")
    sentiment_score = Column(Float, nullable=True)            # -1.0 a 1.0
    extracted_terms = Column(JSON, nullable=True)             # Términos frecuentes extraídos
    metadata_extra = Column(JSON, nullable=True)              # Metadata adicional
    created_at = Column(DateTime(timezone=True), server_default=func.now())
