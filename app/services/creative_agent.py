"""
Agente de Marketing Creativo – Capa de Generación Creativa.
LLM Orchestrator: Generador de Prompts Dinámicos, Estrategia de Marketing,
Creación de Copy Publicitario, Generador de Imágenes API, Generador de Texto.
"""

from sqlalchemy.orm import Session
from app.models.analysis import AnalysisResult
from app.models.campaign import Campaign, AdCopy, GeneratedImage
from app.services.llm_service import call_llm, generate_image
from typing import Optional


async def create_campaign(
    db: Session,
    title: str,
    analysis_id: Optional[int] = None,
    additional_context: Optional[str] = None,
    target_audience: Optional[str] = None,
    channels: Optional[list[str]] = None,
    tone: Optional[str] = None,
) -> Campaign:
    """
    Genera un Plan de Marketing completo (Cuerpo del Plan) usando LLM.
    1. Obtiene contexto del análisis (si existe)
    2. Construye prompt dinámico
    3. Genera estrategia de marketing con LLM
    4. Persiste la campaña
    """
    # 1. Obtener contexto del análisis
    analysis_context = ""
    if analysis_id:
        analysis = db.query(AnalysisResult).filter(AnalysisResult.id == analysis_id).first()
        if analysis:
            analysis_context = f"""
Contexto del análisis de clientes:
{analysis.consolidated_context}

Términos frecuentes detectados: {analysis.frequent_terms}
Insights: {analysis.insights}
"""

    # 2. Prompt dinámico (Generador de Prompts Dinámicos)
    strategy_prompt = f"""Eres un director de marketing creativo. Genera un plan de marketing completo basado en:

TÍTULO DE CAMPAÑA: {title}
{f'PÚBLICO OBJETIVO: {target_audience}' if target_audience else ''}
{f'CANALES: {", ".join(channels)}' if channels else ''}
{f'TONO: {tone}' if tone else ''}
{f'CONTEXTO ADICIONAL: {additional_context}' if additional_context else ''}

{analysis_context}

Genera un plan que incluya:
1. **ESTRATEGIA GENERAL**: Objetivo, posicionamiento y propuesta de valor.
2. **PÚBLICO OBJETIVO**: Definición detallada del target (si no fue proporcionado).
3. **CANALES RECOMENDADOS**: Plataformas y medios con justificación.
4. **CRONOGRAMA SUGERIDO**: Fases de la campaña.
5. **MENSAJES CLAVE**: Mensajes principales para la comunicación.
6. **PRESUPUESTO ESTIMADO**: Rangos por canal.
7. **KPIs DE SEGUIMIENTO**: Métricas para medir el éxito.

Sé específico, creativo y enfocado en resultados medibles."""

    # 3. Generar con LLM
    llm_response = await call_llm(
        prompt=strategy_prompt,
        system_prompt="Eres un experto en marketing digital con 15 años de experiencia creando campañas exitosas.",
    )

    # 4. Persistir
    campaign = Campaign(
        analysis_id=analysis_id,
        title=title,
        strategy=llm_response["content"],
        target_audience=target_audience,
        channels=channels,
        status="draft",
        llm_model_used=llm_response.get("model"),
        prompt_used=strategy_prompt,
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


async def generate_ad_copy(
    db: Session,
    campaign_id: int,
    target_platform: Optional[str] = None,
    tone: Optional[str] = "profesional",
    num_variants: int = 1,
) -> list[AdCopy]:
    """
    Genera copy publicitario para una campaña.
    Creación de Copy Publicitario del diagrama.
    """
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise ValueError(f"Campaña {campaign_id} no encontrada")

    variant_labels = ["A", "B", "C", "D", "E"]
    copies = []

    for i in range(num_variants):
        copy_prompt = f"""Genera un copy publicitario para:

CAMPAÑA: {campaign.title}
ESTRATEGIA: {campaign.strategy[:500]}
{f'PLATAFORMA: {target_platform}' if target_platform else ''}
TONO: {tone}
{f'VARIANTE: {variant_labels[i]} (diferente ángulo creativo)' if num_variants > 1 else ''}

Responde con exactamente este formato:
HEADLINE: [título llamativo de máximo 10 palabras]
BODY: [cuerpo del anuncio, 2-3 oraciones persuasivas]
CTA: [call to action directo]"""

        llm_response = await call_llm(
            prompt=copy_prompt,
            system_prompt="Eres un copywriter publicitario experto en marketing digital.",
            temperature=0.8,
        )

        content = llm_response["content"]

        # Parsear respuesta
        headline = _extract_field(content, "HEADLINE") or f"Copy {variant_labels[i]} - {campaign.title}"
        body = _extract_field(content, "BODY") or content
        cta = _extract_field(content, "CTA") or "¡Descúbrelo ahora!"

        ad_copy = AdCopy(
            campaign_id=campaign_id,
            headline=headline,
            body=body,
            call_to_action=cta,
            target_platform=target_platform,
            tone=tone,
            variant_label=variant_labels[i] if num_variants > 1 else None,
        )
        db.add(ad_copy)
        copies.append(ad_copy)

    db.commit()
    for c in copies:
        db.refresh(c)
    return copies


async def generate_campaign_image(
    db: Session,
    campaign_id: int,
    prompt_override: Optional[str] = None,
    num_images: int = 1,
) -> list[GeneratedImage]:
    """
    Genera imágenes REALES para una campaña usando Gemini Image Generation.
    """
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    if not campaign:
        raise ValueError(f"Campaña {campaign_id} no encontrada")

    images = []
    for i in range(num_images):
        # Auto-generar prompt si no se proporciona
        if prompt_override:
            img_prompt = prompt_override
        else:
            prompt_gen = f"""Genera un prompt en inglés para crear una imagen publicitaria de una campaña de marketing con estas características:

Campaña: {campaign.title}
Estrategia: {campaign.strategy[:500]}
Target: {campaign.target_audience or 'General'}

El prompt debe ser descriptivo, visual y adecuado para generar una imagen profesional de publicidad para redes sociales.
Responde SOLO con el prompt, sin explicaciones adicionales."""

            llm_resp = await call_llm(prompt=prompt_gen, temperature=0.9)
            img_prompt = llm_resp["content"]

        # Generar imagen REAL con Gemini
        img_result = await generate_image(
            prompt=img_prompt,
            campaign_id=campaign_id,
        )

        gen_img = GeneratedImage(
            campaign_id=campaign_id,
            prompt=img_prompt,
            image_url=img_result.get("image_path"),
            image_data_b64=img_result.get("image_b64"),
            model_used=img_result.get("model", "gemini-2.0-flash-exp-image-generation"),
            dimensions="1024x1024",
        )
        db.add(gen_img)
        images.append(gen_img)

    db.commit()
    for img in images:
        db.refresh(img)
    return images


def _extract_field(text: str, field_name: str) -> Optional[str]:
    """Extrae un campo tipo 'FIELD: valor' del texto generado por LLM."""
    import re
    pattern = rf"{field_name}:\s*(.+?)(?:\n[A-Z]+:|$)"
    match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None
