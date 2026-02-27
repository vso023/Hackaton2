"""
Router: Capa de Recolección (Input).
Chatbot Consumidor → Encuestas de Satisfacción → NLP Service.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.survey import SurveyResponse
from app.schemas.survey import (
    SurveyCreate,
    SurveyBatchCreate,
    SurveyOut,
    NLPProcessingResult,
)
from app.services.nlp_service import process_survey_text, get_frequent_terms

router = APIRouter(prefix="/collection", tags=["Capa de Recolección"])


# ── Encuestas ────────────────────────────────────────────
@router.post("/surveys", response_model=SurveyOut, status_code=status.HTTP_201_CREATED)
def create_survey(payload: SurveyCreate, db: Session = Depends(get_db)):
    """
    Recibe una respuesta de encuesta del Chatbot Consumidor.
    Procesa automáticamente con NLP (SpaCy/NLTK pipeline).
    """
    nlp_result = process_survey_text(payload.raw_text)

    survey = SurveyResponse(
        customer_id=payload.customer_id,
        channel=payload.channel,
        raw_text=payload.raw_text,
        processed_text=nlp_result["processed_text"],
        language=payload.language,
        sentiment_score=nlp_result["sentiment_score"],
        extracted_terms=nlp_result["extracted_terms"],
        metadata_extra=payload.metadata_extra,
    )
    db.add(survey)
    db.commit()
    db.refresh(survey)
    return survey


@router.post("/surveys/batch", response_model=list[SurveyOut], status_code=status.HTTP_201_CREATED)
def create_surveys_batch(payload: SurveyBatchCreate, db: Session = Depends(get_db)):
    """Importación masiva de respuestas de encuestas."""
    surveys = []
    for item in payload.responses:
        nlp_result = process_survey_text(item.raw_text)
        survey = SurveyResponse(
            customer_id=item.customer_id,
            channel=item.channel,
            raw_text=item.raw_text,
            processed_text=nlp_result["processed_text"],
            language=item.language,
            sentiment_score=nlp_result["sentiment_score"],
            extracted_terms=nlp_result["extracted_terms"],
            metadata_extra=item.metadata_extra,
        )
        db.add(survey)
        surveys.append(survey)
    db.commit()
    for s in surveys:
        db.refresh(s)
    return surveys


@router.get("/surveys", response_model=list[SurveyOut])
def list_surveys(
    skip: int = 0,
    limit: int = 50,
    channel: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Lista todas las encuestas recolectadas."""
    query = db.query(SurveyResponse)
    if channel:
        query = query.filter(SurveyResponse.channel == channel)
    return query.order_by(SurveyResponse.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/surveys/{survey_id}", response_model=SurveyOut)
def get_survey(survey_id: int, db: Session = Depends(get_db)):
    """Obtiene una encuesta específica."""
    survey = db.query(SurveyResponse).filter(SurveyResponse.id == survey_id).first()
    if not survey:
        raise HTTPException(status_code=404, detail="Encuesta no encontrada")
    return survey


# ── NLP / Filtro de Frecuencias ──────────────────────────
@router.post("/nlp/process", response_model=NLPProcessingResult)
def process_text(payload: SurveyCreate, db: Session = Depends(get_db)):
    """
    Procesa texto con NLP sin guardarlo en BD.
    Útil para pruebas del pipeline NLP Service (SpaCy/NLTK).
    """
    result = process_survey_text(payload.raw_text)
    return NLPProcessingResult(
        survey_id=0,
        processed_text=result["processed_text"],
        sentiment_score=result["sentiment_score"],
        extracted_terms=result["extracted_terms"],
        frequent_terms=result["frequency"],
    )


@router.get("/nlp/frequent-terms")
def get_frequent_terms_endpoint(
    min_freq: int = 3,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """
    Extractor de Términos Frecuentes: analiza todas las encuestas
    y devuelve los términos por encima del umbral de frecuencia.
    """
    surveys = db.query(SurveyResponse).all()
    texts = [s.raw_text for s in surveys]
    if not texts:
        return {"frequent_terms": {}, "total_surveys": 0}
    terms = get_frequent_terms(texts, min_freq=min_freq)
    top_terms = dict(list(terms.items())[:limit])
    return {
        "frequent_terms": top_terms,
        "total_surveys": len(surveys),
        "min_frequency_threshold": min_freq,
    }
