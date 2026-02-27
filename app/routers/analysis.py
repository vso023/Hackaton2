"""
Router: Capa de Análisis Agéntico.
Agente Analista Estratégico → Contexto Consolidado, Métricas & KPIs, ERP/CRM.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.analysis import AnalysisResult, KPIMetric
from app.schemas.analysis import (
    AnalysisCreate,
    AnalysisOut,
    KPICreate,
    KPIOut,
    ERPDataRequest,
)
from app.services.analyst_agent import run_analysis
from app.utils.erp_connector import fetch_erp_data, fetch_crm_data

router = APIRouter(prefix="/analysis", tags=["Capa de Análisis Agéntico"])


# ── Agente Analista Estratégico ──────────────────────────
@router.post("/run", response_model=AnalysisOut, status_code=status.HTTP_201_CREATED)
async def execute_analysis(payload: AnalysisCreate, db: Session = Depends(get_db)):
    """
    Ejecuta el pipeline completo del Agente Analista Estratégico:
    1. Extrae términos frecuentes de las encuestas
    2. Genera contexto consolidado vía LLM
    3. Calcula KPIs automáticos
    """
    result = await run_analysis(
        db=db,
        title=payload.title,
        survey_ids=payload.survey_ids,
        period_start=payload.period_start,
        period_end=payload.period_end,
    )
    return result


@router.get("/results", response_model=list[AnalysisOut])
def list_analyses(skip: int = 0, limit: int = 20, db: Session = Depends(get_db)):
    """Lista todos los análisis realizados."""
    return (
        db.query(AnalysisResult)
        .order_by(AnalysisResult.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


@router.get("/results/{analysis_id}", response_model=AnalysisOut)
def get_analysis(analysis_id: int, db: Session = Depends(get_db)):
    """Obtiene un análisis específico con su contexto consolidado."""
    analysis = db.query(AnalysisResult).filter(AnalysisResult.id == analysis_id).first()
    if not analysis:
        raise HTTPException(status_code=404, detail="Análisis no encontrado")
    return analysis


# ── Métricas & KPIs ──────────────────────────────────────
@router.post("/kpis", response_model=KPIOut, status_code=status.HTTP_201_CREATED)
def create_kpi(payload: KPICreate, db: Session = Depends(get_db)):
    """Registra una métrica KPI manualmente o desde ERP/CRM."""
    kpi = KPIMetric(
        analysis_id=payload.analysis_id,
        metric_name=payload.metric_name,
        metric_value=payload.metric_value,
        metric_unit=payload.metric_unit,
        category=payload.category,
        source=payload.source,
    )
    db.add(kpi)
    db.commit()
    db.refresh(kpi)
    return kpi


@router.get("/kpis", response_model=list[KPIOut])
def list_kpis(
    analysis_id: Optional[int] = None,
    category: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Lista KPIs, opcionalmente filtrados por análisis o categoría."""
    query = db.query(KPIMetric)
    if analysis_id:
        query = query.filter(KPIMetric.analysis_id == analysis_id)
    if category:
        query = query.filter(KPIMetric.category == category)
    return query.order_by(KPIMetric.recorded_at.desc()).all()


# ── ERP / CRM Connector ─────────────────────────────────
@router.post("/erp/query")
async def query_erp(payload: ERPDataRequest):
    """
    Consulta datos del ERP externo.
    El Agente Analista usa esto para obtener métricas de ventas,
    clientes, inventario, etc.
    """
    data = await fetch_erp_data(
        data_type=payload.data_type,
        filters=payload.filters,
        date_from=payload.date_from,
        date_to=payload.date_to,
    )
    return data


@router.post("/crm/query")
async def query_crm(payload: ERPDataRequest):
    """Consulta datos del CRM externo (leads, contactos, deals)."""
    data = await fetch_crm_data(
        data_type=payload.data_type,
        filters=payload.filters,
    )
    return data
