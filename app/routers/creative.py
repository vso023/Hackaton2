"""
Router: Capa de Generación Creativa.
Agente de Marketing Creativo (LLM Orchestrator) → Campañas, Copies, Imágenes.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.campaign import Campaign, AdCopy, GeneratedImage
from app.schemas.campaign import (
    CampaignCreate,
    CampaignOut,
    CampaignStatusUpdate,
    AdCopyCreate,
    AdCopyOut,
    ImageGenerateRequest,
    ImageOut,
)
from app.services.creative_agent import (
    create_campaign,
    generate_ad_copy,
    generate_campaign_image,
)

router = APIRouter(prefix="/creative", tags=["Capa de Generación Creativa"])


# ── Campañas / Plan de Marketing ─────────────────────────
@router.post("/campaigns", response_model=CampaignOut, status_code=status.HTTP_201_CREATED)
async def create_new_campaign(payload: CampaignCreate, db: Session = Depends(get_db)):
    """
    Genera un Plan de Marketing completo usando el LLM Orchestrator.
    Crea Estrategia de Marketing (Cuerpo del Plan) + Generador de Texto (Plan Completo).
    """
    campaign = await create_campaign(
        db=db,
        title=payload.title,
        analysis_id=payload.analysis_id,
        additional_context=payload.additional_context,
        target_audience=payload.target_audience,
        channels=payload.channels,
        tone=payload.tone,
    )
    return campaign


@router.get("/campaigns", response_model=list[CampaignOut])
def list_campaigns(
    skip: int = 0,
    limit: int = 20,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Lista todas las campañas generadas."""
    query = db.query(Campaign)
    if status_filter:
        query = query.filter(Campaign.status == status_filter)
    return query.order_by(Campaign.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/campaigns/{campaign_id}", response_model=CampaignOut)
def get_campaign(campaign_id: int, db: Session = Depends(get_db)):
    """Obtiene una campaña específica con su plan de marketing."""
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaña no encontrada")
    return campaign


@router.patch("/campaigns/{campaign_id}/status", response_model=CampaignOut)
def update_campaign_status(
    campaign_id: int,
    payload: CampaignStatusUpdate,
    db: Session = Depends(get_db),
):
    """Actualiza el estado de una campaña (draft → review → approved → active)."""
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaña no encontrada")
    campaign.status = payload.status
    db.commit()
    db.refresh(campaign)
    return campaign


# ── Copy Publicitario ────────────────────────────────────
@router.post("/ad-copies", response_model=list[AdCopyOut], status_code=status.HTTP_201_CREATED)
async def create_ad_copies(payload: AdCopyCreate, db: Session = Depends(get_db)):
    """
    Genera copy publicitario (Creación de Copy Publicitario).
    Soporta variantes A/B para testing.
    """
    try:
        copies = await generate_ad_copy(
            db=db,
            campaign_id=payload.campaign_id,
            target_platform=payload.target_platform,
            tone=payload.tone,
            num_variants=payload.num_variants,
        )
        return copies
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/ad-copies/{campaign_id}", response_model=list[AdCopyOut])
def list_ad_copies(campaign_id: int, db: Session = Depends(get_db)):
    """Lista todos los copies de una campaña."""
    return (
        db.query(AdCopy)
        .filter(AdCopy.campaign_id == campaign_id)
        .order_by(AdCopy.created_at.desc())
        .all()
    )


# ── Generación de Imágenes ───────────────────────────────
@router.post("/images", response_model=list[ImageOut], status_code=status.HTTP_201_CREATED)
async def generate_images(payload: ImageGenerateRequest, db: Session = Depends(get_db)):
    """
    Generador de Imágenes API (DALL-E 3 / Stable Diffusion).
    Genera imágenes publicitarias para campañas.
    """
    try:
        images = await generate_campaign_image(
            db=db,
            campaign_id=payload.campaign_id,
            prompt_override=payload.prompt_override,
            model=payload.model,
            dimensions=payload.dimensions,
            num_images=payload.num_images,
        )
        return images
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/images/{campaign_id}", response_model=list[ImageOut])
def list_images(campaign_id: int, db: Session = Depends(get_db)):
    """Lista todas las imágenes generadas para una campaña."""
    return (
        db.query(GeneratedImage)
        .filter(GeneratedImage.campaign_id == campaign_id)
        .order_by(GeneratedImage.created_at.desc())
        .all()
    )
