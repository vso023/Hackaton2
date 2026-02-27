"""
Schemas Pydantic – Capa de Análisis Agéntico.
Agente Analista Estratégico: contexto consolidado, KPIs, métricas.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ── Analysis ─────────────────────────────────────────────
class AnalysisCreate(BaseModel):
    title: str = Field(..., max_length=200)
    survey_ids: Optional[list[int]] = Field(
        default=None, description="IDs de encuestas a analizar; vacío = todas las nuevas"
    )
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None


class AnalysisOut(BaseModel):
    id: int
    title: str
    consolidated_context: str
    frequent_terms: Optional[dict] = None
    insights: Optional[list[str]] = None
    recommendations: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── KPI ──────────────────────────────────────────────────
class KPICreate(BaseModel):
    analysis_id: Optional[int] = None
    metric_name: str = Field(..., max_length=100, examples=["NPS", "CSAT", "churn_rate"])
    metric_value: float
    metric_unit: Optional[str] = None
    category: Optional[str] = None
    source: str = Field(default="calculated", examples=["calculated", "erp", "crm"])


class KPIOut(BaseModel):
    id: int
    analysis_id: Optional[int] = None
    metric_name: str
    metric_value: float
    metric_unit: Optional[str] = None
    category: Optional[str] = None
    source: str
    recorded_at: datetime

    model_config = {"from_attributes": True}


class ERPDataRequest(BaseModel):
    """Solicitud de datos al ERP/CRM."""
    data_type: str = Field(..., examples=["sales", "customers", "inventory", "invoices"])
    filters: Optional[dict] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
