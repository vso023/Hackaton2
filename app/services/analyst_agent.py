"""
Agente Analista Estratégico – Capa de Análisis Agéntico.
Extractor de Términos Frecuentes + Generador de Contexto Consolidado.
Conecta con Base de Datos y ERP/CRM para métricas y KPIs.
"""

from sqlalchemy.orm import Session
from app.models.survey import SurveyResponse
from app.models.analysis import AnalysisResult, KPIMetric
from app.services.nlp_service import get_frequent_terms, process_survey_text
from app.services.llm_service import call_llm
from typing import Optional
from datetime import datetime


async def run_analysis(
    db: Session,
    title: str,
    survey_ids: Optional[list[int]] = None,
    period_start: Optional[datetime] = None,
    period_end: Optional[datetime] = None,
) -> AnalysisResult:
    """
    Pipeline completo del Agente Analista Estratégico:
    1. Recopilar respuestas de encuestas
    2. Extraer términos frecuentes (Filtro de Frecuencias)
    3. Generar contexto consolidado vía LLM
    4. Producir insights y recomendaciones
    5. Persistir resultado en BD
    """
    # 1. Obtener encuestas
    query = db.query(SurveyResponse)
    if survey_ids:
        query = query.filter(SurveyResponse.id.in_(survey_ids))
    if period_start:
        query = query.filter(SurveyResponse.created_at >= period_start)
    if period_end:
        query = query.filter(SurveyResponse.created_at <= period_end)
    surveys = query.all()

    if not surveys:
        # Crear resultado vacío
        result = AnalysisResult(
            title=title,
            consolidated_context="No se encontraron encuestas para analizar.",
            frequent_terms={},
            source_survey_ids=[],
            insights=["No hay datos disponibles para generar insights."],
        )
        db.add(result)
        db.commit()
        db.refresh(result)
        return result

    # 2. Extraer términos frecuentes
    raw_texts = [s.raw_text for s in surveys]
    frequent_terms = get_frequent_terms(raw_texts, min_freq=2)

    # 3. Generar contexto consolidado con LLM
    terms_summary = ", ".join(
        [f"{term} ({count})" for term, count in list(frequent_terms.items())[:20]]
    )
    survey_sample = "\n".join(
        [f"- {s.raw_text[:200]}" for s in surveys[:10]]
    )

    consolidation_prompt = f"""Eres un analista estratégico de marketing. Analiza las siguientes respuestas de clientes y genera:

1. CONTEXTO CONSOLIDADO: Un resumen ejecutivo de los sentimientos y opiniones de los clientes.
2. INSIGHTS CLAVE: Lista de 3-5 insights principales.
3. RECOMENDACIONES: Acciones estratégicas recomendadas.

Términos más frecuentes: {terms_summary}
Total de respuestas analizadas: {len(surveys)}

Muestra de respuestas:
{survey_sample}

Responde en formato estructurado."""

    llm_response = await call_llm(
        prompt=consolidation_prompt,
        system_prompt="Eres un experto analista de marketing con experiencia en análisis de feedback de clientes.",
    )

    # 4. Construir resultado
    result = AnalysisResult(
        title=title,
        consolidated_context=llm_response["content"],
        frequent_terms=frequent_terms,
        source_survey_ids=[s.id for s in surveys],
        insights=[
            f"Se analizaron {len(surveys)} respuestas de clientes.",
            f"Se identificaron {len(frequent_terms)} términos frecuentes.",
            f"Términos top: {', '.join(list(frequent_terms.keys())[:5])}",
        ],
        recommendations=llm_response["content"],
        period_start=period_start,
        period_end=period_end,
    )
    db.add(result)
    db.commit()
    db.refresh(result)

    # 5. Generar KPIs básicos automáticos
    sentiments = [s.sentiment_score for s in surveys if s.sentiment_score is not None]
    if sentiments:
        avg_sentiment = sum(sentiments) / len(sentiments)
        kpi = KPIMetric(
            analysis_id=result.id,
            metric_name="avg_sentiment",
            metric_value=round(avg_sentiment, 3),
            metric_unit="score",
            category="satisfaction",
            source="calculated",
        )
        db.add(kpi)

        # NPS simplificado
        promoters = sum(1 for s in sentiments if s > 0.3)
        detractors = sum(1 for s in sentiments if s < -0.3)
        nps = round(((promoters - detractors) / len(sentiments)) * 100, 1)
        kpi_nps = KPIMetric(
            analysis_id=result.id,
            metric_name="NPS",
            metric_value=nps,
            metric_unit="score",
            category="satisfaction",
            source="calculated",
        )
        db.add(kpi_nps)
        db.commit()

    return result
