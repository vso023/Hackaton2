"""
Modelos: Resultados de análisis y métricas KPI.
Capa de Análisis Agéntico → Agente Analista Estratégico.
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, Float, JSON, ForeignKey
from sqlalchemy.sql import func
from app.database import Base


class AnalysisResult(Base):
    """Contexto consolidado generado por el Agente Analista."""
    __tablename__ = "analysis_results"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    consolidated_context = Column(Text, nullable=False)       # Contexto consolidado
    frequent_terms = Column(JSON, nullable=True)               # Top términos frecuentes
    source_survey_ids = Column(JSON, nullable=True)            # IDs de encuestas analizadas
    insights = Column(JSON, nullable=True)                     # Insights clave detectados
    recommendations = Column(Text, nullable=True)              # Recomendaciones estratégicas
    period_start = Column(DateTime, nullable=True)
    period_end = Column(DateTime, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class KPIMetric(Base):
    """Métricas y KPIs del Agente Analista → ERP/CRM."""
    __tablename__ = "kpi_metrics"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("analysis_results.id"), nullable=True)
    metric_name = Column(String(100), nullable=False)          # NPS, CSAT, churn_rate, etc.
    metric_value = Column(Float, nullable=False)
    metric_unit = Column(String(50), nullable=True)
    category = Column(String(100), nullable=True)              # satisfaction, retention, revenue
    source = Column(String(50), default="calculated")          # calculated, erp, crm
    metadata_extra = Column(JSON, nullable=True)
    recorded_at = Column(DateTime(timezone=True), server_default=func.now())
