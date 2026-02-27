"""
Router: Capa de Interfaz de Decisión.
Chatbot Estratégico (Interfaz de Kelsier) → Owner Chatbot → Conversaciones Estratégicas.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.conversation import Conversation, Message
from app.models.campaign import Campaign
from app.models.analysis import AnalysisResult
from app.schemas.conversation import (
    ConversationCreate,
    ConversationOut,
    MessageCreate,
    MessageOut,
    ChatResponse,
)
from app.services.llm_service import call_llm

router = APIRouter(prefix="/decision", tags=["Capa de Interfaz de Decisión"])


# ── Conversaciones ───────────────────────────────────────
@router.post("/conversations", response_model=ChatResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(payload: ConversationCreate, db: Session = Depends(get_db)):
    """
    Inicia una nueva conversación estratégica con el Owner Chatbot (Kelsier).
    El dueño del negocio envía su primer mensaje y recibe respuesta del chatbot.
    """
    conversation = Conversation(
        owner_id=payload.owner_id,
        title=payload.title or "Conversación estratégica",
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    # Guardar mensaje del usuario
    user_msg = Message(
        conversation_id=conversation.id,
        role="user",
        content=payload.initial_message,
    )
    db.add(user_msg)
    db.commit()
    db.refresh(user_msg)

    # Generar respuesta del chatbot estratégico
    system_prompt = """Eres Kelsier, un asistente estratégico de marketing impulsado por IA. 
Tu rol es ayudar al dueño del negocio a tomar decisiones estratégicas basadas en datos.
Tienes acceso a análisis de feedback de clientes, campañas de marketing generadas por IA, 
y métricas del negocio. Responde de forma concisa, estratégica y orientada a la acción.
Siempre sugiere próximos pasos concretos."""

    llm_response = await call_llm(
        prompt=payload.initial_message,
        system_prompt=system_prompt,
    )

    assistant_msg = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=llm_response["content"],
        model_used=llm_response.get("model"),
        tokens_used=llm_response.get("tokens_used"),
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return ChatResponse(
        user_message=MessageOut.model_validate(user_msg),
        assistant_message=MessageOut.model_validate(assistant_msg),
    )


@router.post("/conversations/{conversation_id}/messages", response_model=ChatResponse)
async def send_message(
    conversation_id: int,
    payload: MessageCreate,
    db: Session = Depends(get_db),
):
    """
    Envía un mensaje en una conversación existente.
    Incluye historial y opcionalmente contexto de campañas/análisis.
    """
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")

    # Guardar mensaje del usuario
    user_msg = Message(
        conversation_id=conversation_id,
        role="user",
        content=payload.content,
    )
    db.add(user_msg)
    db.commit()
    db.refresh(user_msg)

    # Construir contexto enriquecido
    extra_context = ""
    referenced_data = {}

    if payload.include_campaign_context:
        campaign = (
            db.query(Campaign)
            .filter(Campaign.id == payload.include_campaign_context)
            .first()
        )
        if campaign:
            extra_context += f"\n\n[CONTEXTO DE CAMPAÑA '{campaign.title}']\n{campaign.strategy[:1000]}"
            referenced_data["campaign"] = {"id": campaign.id, "title": campaign.title}

    if payload.include_analysis_context:
        analysis = (
            db.query(AnalysisResult)
            .filter(AnalysisResult.id == payload.include_analysis_context)
            .first()
        )
        if analysis:
            extra_context += f"\n\n[CONTEXTO DE ANÁLISIS '{analysis.title}']\n{analysis.consolidated_context[:1000]}"
            referenced_data["analysis"] = {"id": analysis.id, "title": analysis.title}

    # Obtener historial de la conversación
    history = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .limit(20)
        .all()
    )

    # Construir prompt con historial
    history_text = "\n".join(
        [f"{'Usuario' if m.role == 'user' else 'Kelsier'}: {m.content}" for m in history[:-1]]
    )

    full_prompt = f"""Historial de conversación:
{history_text}

{extra_context}

Usuario: {payload.content}

Responde como Kelsier, el asistente estratégico."""

    system_prompt = """Eres Kelsier, un asistente estratégico de marketing impulsado por IA.
Tu rol es ayudar al dueño del negocio a tomar decisiones estratégicas basadas en datos.
Responde de forma concisa, estratégica y orientada a la acción."""

    llm_response = await call_llm(prompt=full_prompt, system_prompt=system_prompt)

    assistant_msg = Message(
        conversation_id=conversation_id,
        role="assistant",
        content=llm_response["content"],
        model_used=llm_response.get("model"),
        tokens_used=llm_response.get("tokens_used"),
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return ChatResponse(
        user_message=MessageOut.model_validate(user_msg),
        assistant_message=MessageOut.model_validate(assistant_msg),
        referenced_data=referenced_data if referenced_data else None,
    )


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    skip: int = 0,
    limit: int = 20,
    owner_id: str = None,
    db: Session = Depends(get_db),
):
    """Lista todas las conversaciones estratégicas."""
    query = db.query(Conversation)
    if owner_id:
        query = query.filter(Conversation.owner_id == owner_id)
    return query.order_by(Conversation.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
def get_conversation_messages(conversation_id: int, db: Session = Depends(get_db)):
    """Obtiene todos los mensajes de una conversación."""
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversación no encontrada")
    return (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .all()
    )
