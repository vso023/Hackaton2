"""
Agente Proactivo Kelsier – El cerebro autónomo.

Este agente NO espera instrucciones. Él mismo:
  1. Analiza las opiniones de clientes periódicamente
  2. Cruza con datos de productos (costo, precio, margen)
  3. Detecta problemas (ej: "las quejas son por precio")
  4. Calcula precios óptimos basados en costos reales
  5. Genera campañas de marketing automáticamente
  6. Le escribe al dueño con su análisis y propuestas

Es un agente, no un chatbot.
"""

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta
from typing import Optional

from app.config import get_settings
from app.database import SessionLocal
from app.models.survey import SurveyResponse
from app.models.product import Product, AgentAction
from app.models.campaign import Campaign, AdCopy
from app.models.analysis import AnalysisResult, KPIMetric
from app.services.llm_service import call_llm
from app.services.creative_agent import create_campaign, generate_ad_copy, generate_campaign_image

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Referencia al bot de Telegram (se inyecta desde main.py) ──
_owner_bot_app = None
_agent_running = False


def set_owner_bot(bot_app):
    """Inyecta referencia al bot para enviar mensajes proactivos."""
    global _owner_bot_app
    _owner_bot_app = bot_app
    logger.info("Agente proactivo: bot Kelsier vinculado")


async def _send_to_owner(text):
    """Envia un mensaje proactivo al dueno via Telegram. Acepta str o list[str]."""
    if not _owner_bot_app:
        logger.warning("Agente: no hay bot configurado para enviar mensajes")
        return

    # Normalizar: si es string, convertir a lista
    if isinstance(text, str):
        sections = [text]
    else:
        sections = text

    for chat_id in settings.TELEGRAM_OWNER_CHAT_IDS:
        for section in sections:
            if not section.strip():
                continue
            try:
                # Dividir secciones largas
                if len(section) > 4000:
                    chunks = _smart_split_agent(section, max_len=4000)
                    for chunk in chunks:
                        await _owner_bot_app.bot.send_message(
                            chat_id=int(chat_id), text=chunk
                        )
                else:
                    await _owner_bot_app.bot.send_message(
                        chat_id=int(chat_id), text=section
                    )
            except Exception as e:
                logger.error(f"Agente: error enviando a {chat_id}: {e}")
        logger.info(f"Agente -> Owner {chat_id}: {len(sections)} secciones enviadas")


def _smart_split_agent(text: str, max_len: int = 4000) -> list[str]:
    """Divide texto largo respetando saltos de linea y palabras."""
    if len(text) <= max_len:
        return [text]
    chunks = []
    remaining = text
    while remaining:
        if len(remaining) <= max_len:
            chunks.append(remaining)
            break
        split_pos = remaining.rfind("\n", 0, max_len)
        if split_pos == -1 or split_pos < max_len // 2:
            split_pos = remaining.rfind(" ", 0, max_len)
        if split_pos == -1 or split_pos < max_len // 2:
            split_pos = max_len
        chunks.append(remaining[:split_pos].rstrip())
        remaining = remaining[split_pos:].lstrip()
    return chunks


async def _send_images_to_owner(images: list):
    """Envía las imágenes generadas como fotos al dueño por Telegram."""
    if not _owner_bot_app or not images:
        return

    import io

    for chat_id in settings.TELEGRAM_OWNER_CHAT_IDS:
        for img in images:
            try:
                # image_data_b64 esta en el modelo GeneratedImage
                b64_data = getattr(img, "image_data_b64", None)
                image_path = getattr(img, "image_url", None)  # es filepath en realidad

                if b64_data:
                    import base64
                    img_bytes = base64.b64decode(b64_data)
                    photo = io.BytesIO(img_bytes)
                    photo.name = "campaign_image.png"
                    await _owner_bot_app.bot.send_photo(
                        chat_id=int(chat_id),
                        photo=photo,
                        caption=f"Imagen publicitaria generada por IA",
                    )
                elif image_path and os.path.exists(image_path):
                    with open(image_path, "rb") as f:
                        await _owner_bot_app.bot.send_photo(
                            chat_id=int(chat_id),
                            photo=f,
                            caption=f"Imagen publicitaria generada por IA",
                        )
                logger.info(f"Agente -> Owner {chat_id}: imagen enviada")
            except Exception as e:
                logger.error(f"Error enviando imagen a {chat_id}: {e}")


# ═════════════════════════════════════════════════════════
#  ANÁLISIS DE FEEDBACK + PRODUCTOS (el cerebro)
# ═════════════════════════════════════════════════════════

async def _gather_feedback_data(db) -> dict:
    """Recopila y estructura todos los datos de feedback."""
    recent = (
        db.query(SurveyResponse)
        .order_by(SurveyResponse.created_at.desc())
        .limit(200)
        .all()
    )
    if not recent:
        return {}

    # Estadísticas generales
    scores = [r.sentiment_score for r in recent if r.sentiment_score is not None]
    avg_sentiment = sum(scores) / len(scores) if scores else 0

    # Categorías, aspectos, intenciones del NLP
    categories = {}
    aspects = {}
    intents = {}
    keywords = {}
    complaints = []
    praises = []

    for r in recent:
        meta = r.metadata_extra or {}
        for cat in meta.get("categories", []):
            categories[cat] = categories.get(cat, 0) + 1
        entities = meta.get("entities", {})
        for asp in entities.get("aspectos", []):
            aspects[asp] = aspects.get(asp, 0) + 1
        intent = meta.get("intent", "")
        if intent:
            intents[intent] = intents.get(intent, 0) + 1
        for kw in meta.get("keywords", r.extracted_terms or []):
            keywords[kw] = keywords.get(kw, 0) + 1

        # Separar quejas de elogios
        if r.sentiment_score is not None:
            if r.sentiment_score < -0.2:
                complaints.append({
                    "text": r.raw_text,
                    "score": r.sentiment_score,
                    "categories": meta.get("categories", []),
                    "summary": meta.get("summary", r.raw_text[:150]),
                    "productos_mencionados": entities.get("productos", []),
                    "aspectos": entities.get("aspectos", []),
                })
            elif r.sentiment_score > 0.3:
                praises.append({
                    "text": r.raw_text,
                    "score": r.sentiment_score,
                    "summary": meta.get("summary", r.raw_text[:150]),
                    "productos_mencionados": entities.get("productos", []),
                })

    return {
        "total": len(recent),
        "avg_sentiment": avg_sentiment,
        "categories": dict(sorted(categories.items(), key=lambda x: x[1], reverse=True)),
        "aspects": dict(sorted(aspects.items(), key=lambda x: x[1], reverse=True)),
        "intents": dict(sorted(intents.items(), key=lambda x: x[1], reverse=True)),
        "keywords": dict(sorted(keywords.items(), key=lambda x: x[1], reverse=True)[:20]),
        "complaints": complaints[:20],
        "praises": praises[:10],
        "complaint_ratio": len(complaints) / max(len(recent), 1),
    }


async def _gather_product_data(db) -> list[dict]:
    """Obtiene datos de todos los productos activos."""
    products = db.query(Product).filter(Product.activo == True).all()
    result = []
    for p in products:
        p.calcular_margen()
        result.append({
            "id": p.id,
            "name": p.name,
            "category": p.category,
            "cost_insumos": p.cost_insumos,
            "cost_mano_obra": p.cost_mano_obra,
            "cost_operativo": p.cost_operativo,
            "cost_total": p.cost_total,
            "precio_actual": p.precio_actual,
            "margen_porcentaje": p.margen_porcentaje,
            "margen_absoluto": p.margen_absoluto,
            "unidad": p.unidad,
        })
    return result


# ═════════════════════════════════════════════════════════
#  CREATIVE BRIEF — El "script" para la capa creativa
# ═════════════════════════════════════════════════════════

def _build_creative_brief(analysis: dict) -> str:
    """
    Toma el análisis JSON del agente y construye un BRIEF CREATIVO
    estructurado — el "script" que se envía al LLM creativo.

    Incluye los PROBLEMAS POR PRODUCTO detectados y las soluciones.
    """
    camp = analysis.get("campana_propuesta", {})
    precios = analysis.get("analisis_precios", {})
    problemas = analysis.get("problemas_por_producto", [])

    brief = f"""=== BRIEF CREATIVO / SCRIPT PARA CAMPANA ===

CONTEXTO DEL NEGOCIO:
Problema detectado: {analysis.get('problema_principal', 'N/A')}
Causa raíz: {analysis.get('causa_raiz', 'N/A')}
Diagnóstico: {analysis.get('diagnostico', 'N/A')}
Nivel de urgencia: {analysis.get('prioridad', 'media').upper()}
Confianza del análisis: {analysis.get('confianza', 0):.0%}
"""

    # ── Problemas por producto (el corazón del brief) ──
    if problemas:
        brief += f"\nPROBLEMAS DETECTADOS POR PRODUCTO:\n{'─' * 40}\n"
        for prob in problemas:
            brief += (
                f"\n- {prob.get('producto', '?')}:\n"
                f"   Problema: {prob.get('problema', 'N/A')}\n"
                f"   Tipo: {prob.get('tipo_problema', 'N/A')}\n"
                f"   Menciones: {prob.get('total_menciones', 0)} totales, "
                f"{prob.get('menciones_negativas', 0)} negativas\n"
                f"   Solución: {prob.get('solucion_propuesta', 'N/A')}\n"
            )
            if prob.get("requiere_cambio_precio"):
                brief += (
                    f"   Precio: ${prob.get('precio_actual', 0):.2f} -> "
                    f"${prob.get('precio_sugerido', 0):.2f}\n"
                )
            frases = prob.get("frases_clientes", [])
            if frases:
                brief += "   Clientes dicen:\n"
                for frase in frases[:3]:
                    brief += f"     - \"{frase}\"\n"

    brief += f"""
OBJETIVO DE LA CAMPANA:
{camp.get('objetivo', 'Abordar el problema principal detectado')}

MENSAJE CENTRAL:
{camp.get('mensaje_principal', 'N/A')}

CONTEXTO VISUAL:
{camp.get('contexto_visual', 'Imagenes que comuniquen la solucion al problema principal')}

PUBLICO OBJETIVO:
{camp.get('publico_objetivo', 'Clientes actuales y potenciales')}

CANALES SELECCIONADOS:
{', '.join(camp.get('canales', ['instagram', 'facebook', 'whatsapp']))}

DURACION: {camp.get('duracion_dias', 14)} dias

ACCIONES CLAVE:
"""
    for i, acc in enumerate(camp.get("acciones", []), 1):
        brief += f"  {i}. {acc}\n"

    # Incluir contexto de precios si aplica
    if precios.get("hay_problema_precio"):
        brief += f"""
CONTEXTO DE PRECIOS (importante para el copy):
Estrategia de precios: {precios.get('estrategia_precio', '')}
Productos afectados:
"""
        for prod in precios.get("productos_afectados", []):
            brief += (
                f"  - {prod.get('producto', '?')}: "
                f"${prod.get('precio_actual', 0):.2f} -> ${prod.get('precio_sugerido', 0):.2f} "
                f"({prod.get('razon', '')})\n"
            )

    brief += f"""
KPIs DE EXITO:
{', '.join(camp.get('kpis', ['engagement', 'conversiones']))}

NOTAS PARA EL CREATIVO:
- El copy debe atacar directamente: "{analysis.get('problema_principal', '')}"
- Tono: empatico con los clientes pero orientado a resultados
- Destacar la propuesta de valor del negocio
- Si hay ajuste de precios, comunicarlo como beneficio, no como disculpa
- Las imagenes DEBEN reflejar la solucion al problema detectado
"""
    return brief


async def _generate_creative_materials(db, analysis: dict) -> dict:
    """
    Pipeline completo de generación creativa orientado a PROBLEMAS:
    1. Auto-aplica ajustes de precio si el análisis lo recomienda
    2. Construye el creative brief (script)
    3. Llama a creative_agent.create_campaign() con el brief
    4. Genera ad copies para múltiples plataformas con variantes A/B
    5. Genera imágenes publicitarias con prompts específicos del problema/solución
    6. Retorna todo organizado
    """
    camp_data = analysis.get("campana_propuesta", {})
    precios = analysis.get("analisis_precios", {})
    problemas = analysis.get("problemas_por_producto", [])
    img_specs = analysis.get("imagenes_publicitarias", [])

    # ── 0. AUTO-APLICAR ajustes de precio si hay problema ──
    precios_aplicados = []
    if precios.get("hay_problema_precio"):
        for prod_data in precios.get("productos_afectados", []):
            nombre = prod_data.get("producto", "")
            precio_nuevo = prod_data.get("precio_sugerido")
            if not nombre or not precio_nuevo:
                continue
            producto = (
                db.query(Product)
                .filter(Product.name.ilike(f"%{nombre}%"))
                .first()
            )
            if producto and precio_nuevo < producto.precio_actual:
                old_price = producto.precio_actual
                producto.precio_actual = precio_nuevo
                producto.calcular_margen()
                precios_aplicados.append({
                    "producto": producto.name,
                    "precio_anterior": old_price,
                    "precio_nuevo": precio_nuevo,
                    "nuevo_margen": producto.margen_porcentaje,
                })
                logger.info(
                    f"Precio auto-ajustado: {producto.name} "
                    f"${old_price:.2f} → ${precio_nuevo:.2f} (margen {producto.margen_porcentaje:.1f}%)"
                )
        if precios_aplicados:
            db.commit()
            # Registrar acción de cambio de precio
            price_action = AgentAction(
                action_type="auto_price_update",
                trigger="Problema de precio detectado por análisis de feedback",
                analysis=json.dumps(precios_aplicados, ensure_ascii=False, default=str),
                recommendation=precios.get("estrategia_precio", ""),
                data={"precios_aplicados": precios_aplicados},
                status="applied",
            )
            db.add(price_action)
            db.commit()
            logger.info(f"{len(precios_aplicados)} precios auto-ajustados")

    brief = _build_creative_brief(analysis)

    logger.info("Agente: Generando materiales creativos con LLM...")
    logger.info(f"Brief creativo: {len(brief)} caracteres")

    # ── 1. Crear campaña formal via creative_agent ──────────
    try:
        campaign = await create_campaign(
            db=db,
            title=camp_data.get("nombre", "Campaña Kelsier Auto"),
            additional_context=brief,
            target_audience=camp_data.get("publico_objetivo", ""),
            channels=camp_data.get("canales", ["instagram", "facebook", "whatsapp"]),
            tone="empático y directo",
        )
        logger.info(f"Campana creada: #{campaign.id} - {campaign.title}")
    except Exception as e:
        logger.error(f"Error creando campaña: {e}")
        campaign = Campaign(
            title=camp_data.get("nombre", "Campaña Kelsier"),
            strategy=brief,
            target_audience=camp_data.get("publico_objetivo", ""),
            channels=camp_data.get("canales", []),
            status="draft",
            llm_model_used="gemini-2.5-flash",
        )
        db.add(campaign)
        db.commit()
        db.refresh(campaign)
        return {"campaign": campaign, "copies": [], "brief": brief, "precios_aplicados": precios_aplicados}

    # ── 2. Generar Ad Copies para cada plataforma ───────────
    all_copies = []
    platforms = camp_data.get("canales", ["instagram", "facebook", "whatsapp"])

    for platform in platforms[:3]:
        try:
            copies = await generate_ad_copy(
                db=db,
                campaign_id=campaign.id,
                target_platform=platform,
                tone="empático y directo",
                num_variants=2,
            )
            all_copies.extend(copies)
            logger.info(f"Ad copies para {platform}: {len(copies)} variantes")
        except Exception as e:
            logger.error(f"Error generando copies para {platform}: {e}")

    # ── 3. Generar imágenes con prompts ESPECÍFICOS según el tipo de problema ──
    all_images = []

    # Mapear productos a su tipo de problema para enriquecer prompts contextualmente
    producto_tipo = {}
    for prob in problemas:
        producto_tipo[prob.get("producto", "").lower()] = prob.get("tipo_problema", "otro")

    if img_specs:
        for spec in img_specs[:2]:
            try:
                prompt = spec.get("prompt_imagen", "")
                if not prompt:
                    continue

                # Determinar tipo de problema del producto de esta imagen
                prod_name = spec.get("producto_destacado", "").lower()
                tipo = producto_tipo.get(prod_name, "otro")

                # Enriquecer el prompt SOLO con contexto relevante al tipo de problema
                if tipo == "precio" and precios_aplicados:
                    # Solo agregar contexto de precio si el problema ES de precio
                    price_ctx = ", ".join([
                        f"{p['producto']} now ${p['precio_nuevo']:.2f}"
                        for p in precios_aplicados
                        if p['producto'].lower() == prod_name or prod_name in p['producto'].lower()
                    ])
                    if price_ctx:
                        prompt += (
                            f" | Price update: {price_ctx}. "
                            f"Include BOLD text overlay: product name as headline, "
                            f"new price in LARGE typography, a promotional banner like "
                            f"'New Price!' or 'Special Offer!', and a CTA like 'Visit us today!'"
                        )
                elif tipo == "calidad":
                    # Para calidad: reforzar ingredientes premium, mejora de receta
                    prompt += (
                        " | Focus on: premium fresh ingredients, artisan quality, "
                        "improved recipe, handcrafted with care, no price tags. "
                        "Show the quality upgrade and premium ingredients being used. "
                        "Include bold text overlay: product name as headline, "
                        "'Premium Quality!' or 'New Recipe!' slogan, and a CTA like 'Taste the difference!'"
                    )
                elif tipo == "servicio":
                    prompt += (
                        " | Focus on: warm customer service, friendly staff, "
                        "welcoming atmosphere, fast and attentive service. No price tags. "
                        "Include bold text overlay: 'Better Service!' headline, "
                        "a warm slogan, and a CTA like 'Visit us today!'"
                    )

                images = await generate_campaign_image(
                    db=db,
                    campaign_id=campaign.id,
                    prompt_override=prompt,
                    num_images=1,
                )
                all_images.extend(images)
                logger.info(
                    f"Imagen generada - concepto: {spec.get('concepto', '?')[:60]} "
                    f"(tipo: {tipo})"
                )
            except Exception as e:
                logger.error(f"Error generando imagen: {e}")
    else:
        # Fallback: generar imágenes genéricas si no hay specs del agente
        try:
            images = await generate_campaign_image(
                db=db,
                campaign_id=campaign.id,
                num_images=2,
            )
            all_images.extend(images)
        except Exception as e:
            logger.error(f"Error generando imágenes: {e}")

    logger.info(
        f"Pipeline creativo completo: campana #{campaign.id}, "
        f"{len(all_copies)} copies, {len(all_images)} imagenes, "
        f"{len(precios_aplicados)} precios ajustados"
    )

    return {
        "campaign": campaign,
        "copies": all_copies,
        "images": all_images,
        "brief": brief,
        "precios_aplicados": precios_aplicados,
    }




_AGENT_ANALYSIS_PROMPT = """Eres Kelsier, un agente de IA autónomo de marketing estratégico.
Tu trabajo es analizar datos REALES del negocio, detectar PROBLEMAS concretos por producto
y diseñar campañas que resuelvan esos problemas.

## CATÁLOGO DE PRODUCTOS VÁLIDOS:
{valid_products_list}
IMPORTANTE: SOLO los productos listados arriba existen en el inventario.
Si un cliente menciona un producto que NO está en esta lista, IGNORA esa opinión
completamente — es un error del cliente o un producto inexistente.

## DATOS DE FEEDBACK DE CLIENTES:
- Total opiniones: {total}
- Sentimiento promedio: {avg_sentiment:+.2f}
- Ratio de quejas: {complaint_ratio:.0%}
- Categorías detectadas: {categories}
- Aspectos mencionados: {aspects}
- Intenciones: {intents}
- Keywords: {keywords}

## QUEJAS PRINCIPALES (textos reales de clientes):
{complaints_text}

## ELOGIOS PRINCIPALES:
{praises_text}

## DATOS DE PRODUCTOS (costos y precios reales):
{products_text}

## TU TAREA (como agente autónomo):

PASO 1: Analiza las quejas y agrupa por PRODUCTO. SOLO incluye productos del CATÁLOGO VÁLIDO.
        Si una queja menciona un producto que NO existe en el catálogo, descártala.
PASO 2: Para cada producto con problemas, CLASIFICA el tipo de problema:
  - **precio**: el cliente siente que es caro o no vale lo que cuesta
  - **calidad**: sabor, frescura, textura, ingredientes, preparación deficiente
  - **servicio**: atención, tiempo de espera, trato del personal
  - **disponibilidad**: producto agotado o inconsistente
PASO 3: Propón soluciones ESPECÍFICAS según el TIPO de problema:
  - PRECIO → calcula nuevo precio basado en costos reales
  - CALIDAD → propón mejoras concretas: cambiar proveedor de ingredientes, revisar receta,
    mejorar proceso de preparación, control de calidad, etc.
  - SERVICIO → propón capacitación, reorganización, mejoras operativas
  - DISPONIBILIDAD → propón ajustes de inventario o producción
PASO 4: Diseña UNA campaña que ataque los problemas detectados con soluciones PARA CADA TIPO.

Responde con un JSON EXACTO con esta estructura:
{{
  "problema_principal": "<cuál es el problema #1 que detectas>",
  "causa_raiz": "<por qué crees que ocurre este problema>",
  "diagnostico": "<diagnóstico completo en 3-5 oraciones>",

  "problemas_por_producto": [
    {{
      "producto": "<nombre exacto del producto>",
      "total_menciones": <int>,
      "menciones_negativas": <int>,
      "problema": "<descripción del problema detectado>",
      "tipo_problema": "<precio|calidad|servicio|disponibilidad|otro>",
      "frases_clientes": ["<frase real 1>", "<frase real 2>"],
      "solucion_propuesta": "<qué hacer para resolver>",
      "requiere_cambio_precio": <true/false>,
      "precio_actual": <float o null>,
      "precio_sugerido": <float o null>,
      "razon_precio": "<por qué ese nuevo precio>"
    }}
  ],

  "analisis_precios": {{
    "hay_problema_precio": <true/false>,
    "productos_afectados": [
      {{
        "producto": "<nombre>",
        "precio_actual": <float>,
        "costo_total": <float>,
        "margen_actual_pct": <float>,
        "precio_sugerido": <float>,
        "margen_nuevo_pct": <float>,
        "razon": "<por qué este precio>"
      }}
    ],
    "estrategia_precio": "<explicación de la estrategia de precios>"
  }},

  "campana_propuesta": {{
    "nombre": "<nombre creativo de la campaña>",
    "objetivo": "<qué problema resuelve>",
    "mensaje_principal": "<copy/slogan principal que comunica la SOLUCIÓN>",
    "publico_objetivo": "<a quién va dirigida>",
    "canales": ["<canal1>", "<canal2>"],
    "acciones": ["<acción1>", "<acción2>", "<acción3>"],
    "duracion_dias": <int>,
    "kpis": ["<métrica1>", "<métrica2>"],
    "contexto_visual": "<descripción de qué deben comunicar las imágenes publicitarias>"
  }},

  "imagenes_publicitarias": [
    {{
      "concepto": "<qué debe comunicar esta imagen — DEBE coincidir con el tipo de problema>",
      "producto_destacado": "<nombre del producto>",
      "tipo_problema_imagen": "<precio|calidad|servicio|disponibilidad>",
      "mensaje_visual": "<texto o idea que debe verse en la imagen>",
      "prompt_imagen": "<prompt en inglés MUY ESPECÍFICO al TIPO de problema. DEBE incluir instrucciones para texto promocional DENTRO de la imagen: nombre del producto, un eslogan llamativo, y un call-to-action. IMPORTANTE: si el problema es de calidad, NO menciones precios — enfócate en ingredientes premium, frescura, preparación artesanal. Si el problema es de precio, sí incluye el nuevo precio como texto grande.>"
    }},
    {{
      "concepto": "<segunda imagen diferente>",
      "producto_destacado": "<nombre>",
      "tipo_problema_imagen": "<tipo>",
      "mensaje_visual": "<texto/idea>",
      "prompt_imagen": "<prompt en inglés adaptado al tipo de problema, con instrucciones de texto promocional integrado en la imagen>"
    }}
  ],

  "acciones_inmediatas": ["<acción1>", "<acción2>", "<acción3>"],
  "prioridad": "<alta|media|baja>",
  "confianza": <float entre 0 y 1>
}}

REGLAS:
- Basa TODO en los datos reales. No inventes datos.
- SOLO incluye productos del CATÁLOGO VÁLIDO. Si alguien menciona "pastel de vainilla" y no
  está en el catálogo, NO lo incluyas en el análisis — ignóralo completamente.
- En "problemas_por_producto", usa SOLO productos que existan en el CATÁLOGO VÁLIDO.
- Las "frases_clientes" deben ser frases REALES extraídas del feedback.
- DIFERENCIA los tipos de problema y propón soluciones ADECUADAS a cada tipo:
  • PRECIO: calcula precios basados en costos reales (mínimo 20% margen, ideal 35-50%).
    Pon requiere_cambio_precio=true y precio_sugerido.
  • CALIDAD: propón acciones como: "Mejorar la receta", "Cambiar proveedor de ingredientes",
    "Usar ingredientes premium", "Implementar control de calidad diario",
    "Revisar proceso de preparación". NO pongas requiere_cambio_precio=true.
  • SERVICIO: propón capacitación, reorganización de flujo de trabajo, etc.
  • DISPONIBILIDAD: propón ajustes de inventario o producción.
- La campaña debe abordar TODOS los tipos de problemas encontrados, no solo precio.
- Los "prompt_imagen" DEBEN ser específicos al TIPO de problema. NO mezcles tipos.
- TODOS los prompts DEBEN pedir TEXTO PROMOCIONAL INTEGRADO en la imagen: nombre del producto,
  un eslogan/headline llamativo, y un call-to-action (ej: 'Visítanos hoy!', 'Pruébalo ahora!').
  La imagen debe funcionar como ANUNCIO COMPLETO sin necesitar texto adicional debajo.
  Pide tipografía moderna, bold, legible y bien integrada en el diseño.
  Ejemplos por tipo:
  PRECIO → incluir nuevo precio GRANDE como texto en la imagen, oferta, promoción:
    "A vibrant coffee shop promotional poster with BOLD TEXT overlay showing
    'Café Americano' as headline, new price '$25' in large bold typography,
    'Nuevo precio!' banner, 'Visítanos hoy!' call-to-action at bottom,
    premium coffee cup in background, warm atmosphere, modern ad design..."
  CALIDAD → ingredientes premium, frescura, texto de calidad. SIN precios ni ofertas:
    "A premium bakery promotional poster with BOLD TEXT overlay showing
    'Pastel de Chocolate' as headline, 'Receta Mejorada!' or 'Ingredientes Premium!'
    as slogan, 'Prueba la diferencia!' call-to-action, artisan cake with rich
    Belgian cocoa and fresh ingredients in background, golden warm lighting,
    modern typography design, no price tags..."
  SERVICIO → atención al cliente, calidez, texto de servicio:
    "A welcoming cafe promotional poster with BOLD TEXT overlay showing
    'Te atendemos con cariño!' headline, 'Servicio renovado!' slogan,
    friendly baristas smiling, warm atmosphere, 'Visítanos!' CTA,
    modern ad layout..."
  IMPORTANTE: Si el problema es CALIDAD, el prompt de imagen NO debe mencionar
  precios, descuentos ni ofertas. Debe comunicar MEJORA DE CALIDAD e ingredientes.
- Sé concreto y accionable. El dueño necesita ejecutar esto HOY.
- Responde SOLO con el JSON."""


async def run_proactive_analysis(db) -> Optional[dict]:
    """
    Ejecuta el análisis completo del agente:
    1. Recopila feedback + datos de productos
    2. Envía todo a Gemini para análisis
    3. Parsea la respuesta estructurada
    4. Retorna el análisis completo
    """
    feedback = await _gather_feedback_data(db)
    if not feedback or feedback.get("total", 0) < 3:
        logger.info("Agente: insuficientes datos para análisis (<3 opiniones)")
        return None

    products = await _gather_product_data(db)

    # ── Obtener nombres de productos válidos para filtrar ──
    valid_product_names = {p["name"].lower() for p in products}
    valid_products_list = ", ".join([p["name"] for p in products]) if products else "(sin productos registrados)"

    # ── Filtrar quejas: descartar las que mencionan productos inexistentes ──
    def _mentions_invalid_product(complaint: dict) -> bool:
        """Retorna True si la queja menciona un producto que NO existe en el catálogo."""
        prods_mencionados = complaint.get("productos_mencionados", [])
        if not prods_mencionados:
            return False  # No menciona producto específico → la mantenemos
        # Si TODOS los productos mencionados son inválidos, descartar
        for prod in prods_mencionados:
            if any(valid in prod.lower() or prod.lower() in valid for valid in valid_product_names):
                return False  # Al menos uno es válido
        return True  # Todos son inválidos

    original_complaints = feedback["complaints"]
    filtered_complaints = [c for c in original_complaints if not _mentions_invalid_product(c)]
    if len(filtered_complaints) < len(original_complaints):
        removed = len(original_complaints) - len(filtered_complaints)
        logger.info(f"Agente: filtradas {removed} quejas sobre productos inexistentes")

    # Formatear quejas (con texto completo y productos mencionados)
    complaints_lines = []
    for c in filtered_complaints[:20]:
        line = f"- [{c['score']:+.2f}] \"{c['text']}\""
        prods = c.get("productos_mencionados", [])
        if prods:
            line += f" (productos: {', '.join(prods)})"
        asps = c.get("aspectos", [])
        if asps:
            line += f" (aspectos: {', '.join(asps)})"
        cats = c.get("categories", [])
        if cats:
            line += f" (categorías: {', '.join(cats)})"
        complaints_lines.append(line)
    complaints_text = "\n".join(complaints_lines) or "(sin quejas)"

    praises_text = "\n".join([
        f"- [{p['score']:+.2f}] \"{p['text']}\""
        for p in feedback["praises"][:10]
    ]) or "(sin elogios)"

    # Formatear productos
    if products:
        products_text = "\n".join([
            f"- {p['name']}: Costo total=${p['cost_total']:.2f} "
            f"(insumos=${p['cost_insumos']:.2f} + MO=${p['cost_mano_obra']:.2f} + op=${p['cost_operativo']:.2f}) "
            f"→ Precio=${p['precio_actual']:.2f} → Margen={p['margen_porcentaje']:.1f}%"
            for p in products
        ])
    else:
        products_text = "(No hay productos registrados en la BD — infiere del feedback)"

    prompt = _AGENT_ANALYSIS_PROMPT.format(
        valid_products_list=valid_products_list,
        total=feedback["total"],
        avg_sentiment=feedback["avg_sentiment"],
        complaint_ratio=feedback["complaint_ratio"],
        categories=json.dumps(feedback["categories"], ensure_ascii=False),
        aspects=json.dumps(feedback["aspects"], ensure_ascii=False),
        intents=json.dumps(feedback["intents"], ensure_ascii=False),
        keywords=json.dumps(feedback["keywords"], ensure_ascii=False),
        complaints_text=complaints_text,
        praises_text=praises_text,
        products_text=products_text,
    )

    response = await call_llm(
        prompt=prompt,
        system_prompt=(
            "Eres un agente de IA autónomo. Responde SOLO con JSON válido. "
            "Sin explicaciones ni texto adicional. "
            "IMPORTANTE: No uses comillas dobles dentro de los valores de string — "
            "usa comillas simples si necesitas citar algo dentro de un valor. "
            "Asegúrate de que cada string esté correctamente cerrada con comillas dobles."
        ),
        temperature=0.2,
        max_tokens=4096,
        disable_thinking=True,
    )

    raw = response["content"].strip()

    # Parsear JSON — con múltiples intentos de reparación
    try:
        if "```" in raw:
            raw = re.sub(r"^.*?```(?:json)?\s*", "", raw, flags=re.DOTALL)
            raw = re.sub(r"\s*```.*$", "", raw, flags=re.DOTALL)
        json_match = re.search(r"\{.*\}", raw, re.DOTALL)
        if json_match:
            raw = json_match.group(0)

        # Intento 1: directo
        try:
            analysis = json.loads(raw)
        except json.JSONDecodeError:
            # Intento 2: reparar trailing commas
            fixed = re.sub(r",\s*([}\]])", r"\1", raw)
            try:
                analysis = json.loads(fixed)
            except json.JSONDecodeError:
                # Intento 3: reparar comillas sin escapar dentro de strings
                # Reemplazar comillas dobles sueltas dentro de valores por comillas simples
                fixed2 = re.sub(
                    r'(?<=: ")(.*?)(?="(?:,|\s*\n|\s*}))',
                    lambda m: m.group(0).replace('"', "'"),
                    fixed,
                    flags=re.DOTALL,
                )
                try:
                    analysis = json.loads(fixed2)
                except json.JSONDecodeError:
                    # Intento 4: usar el LLM para reparar el JSON
                    logger.warning("Agente: JSON malformado, intentando reparar con LLM...")
                    repair_response = await call_llm(
                        prompt=(
                            "El siguiente JSON tiene errores de sintaxis. "
                            "Repáralo y devuelve SOLO el JSON corregido, sin explicaciones:\n\n"
                            + raw[:3500]
                        ),
                        system_prompt="Devuelve SOLO JSON válido. Nada más.",
                        temperature=0.0,
                        max_tokens=4096,
                        disable_thinking=True,
                    )
                    repaired = repair_response["content"].strip()
                    if "```" in repaired:
                        repaired = re.sub(r"^.*?```(?:json)?\s*", "", repaired, flags=re.DOTALL)
                        repaired = re.sub(r"\s*```.*$", "", repaired, flags=re.DOTALL)
                    repair_match = re.search(r"\{.*\}", repaired, re.DOTALL)
                    if repair_match:
                        repaired = repair_match.group(0)
                    analysis = json.loads(repaired)

    except Exception as e:
        logger.error(f"Agente: error parseando análisis: {e}\nRaw: {raw[:500]}")
        return None

    return analysis


# ═════════════════════════════════════════════════════════
#  FORMATEAR REPORTE PARA TELEGRAM
# ═════════════════════════════════════════════════════════

def _format_agent_report(analysis: dict, copies: list = None, images: list = None, precios_aplicados: list = None) -> list[str]:
    """Convierte el analisis JSON del agente en secciones separadas para Telegram.
    Retorna una lista de strings donde cada elemento es una seccion independiente."""
    prio_label = {"alta": "[ALTA]", "media": "[MEDIA]", "baja": "[BAJA]"}
    prio = analysis.get("prioridad", "media")
    conf = analysis.get("confianza", 0)

    sections: list[str] = []

    # ── Seccion 1: Encabezado + Prioridad ──
    sections.append(
        f"KELSIER - REPORTE AUTONOMO\n"
        f"{'=' * 35}\n"
        f"Prioridad: {prio_label.get(prio, '[---]')} {prio.upper()} "
        f"| Confianza: {conf:.0%}"
    )

    # ── Seccion 2: Problema detectado ──
    sections.append(
        f"PROBLEMA DETECTADO:\n"
        f"{analysis.get('problema_principal', 'N/A')}\n\n"
        f"CAUSA RAIZ:\n"
        f"{analysis.get('causa_raiz', 'N/A')}\n\n"
        f"DIAGNOSTICO:\n"
        f"{analysis.get('diagnostico', 'N/A')}"
    )

    # ── Seccion 3: Problemas por producto ──
    problemas = analysis.get("problemas_por_producto", [])
    if problemas:
        block = f"PROBLEMAS POR PRODUCTO:\n{'─' * 30}\n"
        for prob in problemas:
            tipo = prob.get("tipo_problema", "otro")
            block += (
                f"\n  - {prob.get('producto', '?')}\n"
                f"    Problema: {prob.get('problema', 'N/A')}\n"
                f"    Tipo: {tipo.upper()}\n"
                f"    Menciones: {prob.get('menciones_negativas', 0)}/{prob.get('total_menciones', 0)} negativas\n"
                f"    Solucion: {prob.get('solucion_propuesta', 'N/A')}\n"
            )
            frases = prob.get("frases_clientes", [])
            if frases:
                block += "    Clientes dicen:\n"
                for frase in frases[:2]:
                    block += f'      - "{frase}"\n'
            if prob.get("requiere_cambio_precio") and tipo == "precio":
                block += (
                    f"    Precio: ${prob.get('precio_actual', 0):.2f} -> "
                    f"${prob.get('precio_sugerido', 0):.2f}\n"
                )
        sections.append(block.rstrip())

    # ── Seccion 4: Precios auto-ajustados ──
    if precios_aplicados:
        block = f"PRECIOS AUTO-AJUSTADOS:\n{'─' * 30}\n"
        for p in precios_aplicados:
            block += (
                f"  - {p['producto']}: ${p['precio_anterior']:.2f} -> ${p['precio_nuevo']:.2f} "
                f"(margen {p['nuevo_margen']:.1f}%)\n"
            )
        sections.append(block.rstrip())

    # ── Seccion 5: Analisis de precios ──
    ap = analysis.get("analisis_precios", {})
    if ap.get("hay_problema_precio"):
        block = f"ANALISIS DE PRECIOS:\n{'─' * 30}\n"
        for prod in ap.get("productos_afectados", []):
            block += (
                f"  - {prod.get('producto', '?')}\n"
                f"    Costo: ${prod.get('costo_total', 0):.2f}\n"
                f"    Precio actual: ${prod.get('precio_actual', 0):.2f} "
                f"(margen {prod.get('margen_actual_pct', 0):.0f}%)\n"
                f"    Precio sugerido: ${prod.get('precio_sugerido', 0):.2f} "
                f"(margen {prod.get('margen_nuevo_pct', 0):.0f}%)\n"
                f"    Razon: {prod.get('razon', '')}\n\n"
            )
        block += f"Estrategia: {ap.get('estrategia_precio', '')}"
        sections.append(block.rstrip())

    # ── Seccion 6: Campana propuesta ──
    camp = analysis.get("campana_propuesta", {})
    if camp:
        block = (
            f"CAMPANA PROPUESTA: {camp.get('nombre', '')}\n"
            f"{'─' * 30}\n"
            f"Objetivo: {camp.get('objetivo', '')}\n"
            f"Mensaje: {camp.get('mensaje_principal', '')}\n"
            f"Publico: {camp.get('publico_objetivo', '')}\n"
            f"Canales: {', '.join(camp.get('canales', []))}\n"
            f"Duracion: {camp.get('duracion_dias', '?')} dias\n\n"
            f"ACCIONES:\n"
        )
        for i, acc in enumerate(camp.get("acciones", []), 1):
            block += f"  {i}. {acc}\n"
        block += f"\nKPIs: {', '.join(camp.get('kpis', []))}"
        sections.append(block.rstrip())

    # ── Seccion 7: Acciones inmediatas ──
    acciones = analysis.get("acciones_inmediatas", [])
    if acciones:
        block = "ACCIONES INMEDIATAS:\n"
        for i, a in enumerate(acciones, 1):
            block += f"  {i}. {a}\n"
        sections.append(block.rstrip())

    # ── Seccion 8: Ad Copies generados ──
    if copies:
        block = f"COPIES PUBLICITARIOS GENERADOS:\n{'─' * 30}\n"
        by_platform = {}
        for c in copies:
            plat = getattr(c, "target_platform", "general") or "general"
            by_platform.setdefault(plat, []).append(c)

        for platform, platform_copies in by_platform.items():
            block += f"\n{platform.upper()}:\n"
            for copy in platform_copies:
                variant = f" (Variante {copy.variant_label})" if copy.variant_label else ""
                block += (
                    f"  {variant}\n"
                    f"  Titular: {copy.headline}\n"
                    f"  Texto: {copy.body}\n"
                    f"  CTA: {copy.call_to_action}\n\n"
                )
        sections.append(block.rstrip())

    # ── Seccion 9: Imagenes generadas ──
    num_images = len(images) if images else 0
    if num_images > 0:
        sections.append(
            f"{num_images} IMAGENES PUBLICITARIAS GENERADAS\n"
            "(Las enviare junto con la campana a los clientes cuando apruebes)"
        )

    # ── Seccion 10: Instrucciones finales ──
    sections.append(
        f"{'=' * 35}\n"
        "Este analisis fue generado autonomamente por Kelsier.\n"
        "Los copies e imagenes estan listos para publicar.\n\n"
        "Dime:\n"
        '  - "Actualiza los precios" -> aplico los precios sugeridos\n'
        '  - "Envia la campana" -> la envio a todos los clientes\n'
        "  - O cualquier ajuste que necesites."
    )

    return sections


# ═════════════════════════════════════════════════════════
#  LOOP PRINCIPAL DEL AGENTE (tarea periódica)
# ═════════════════════════════════════════════════════════

async def agent_loop():
    """
    Loop principal del agente proactivo.
    Se ejecuta periódicamente y decide si hay algo que reportar.
    """
    global _agent_running
    _agent_running = True

    logger.info("Agente proactivo Kelsier: ACTIVADO")

    # Esperar a que el sistema se estabilice
    await asyncio.sleep(15)

    consecutive_failures = 0

    while _agent_running:
        try:
            db = SessionLocal()
            try:
                # ── ¿Hay datos suficientes para analizar? ──────
                total_surveys = db.query(SurveyResponse).count()
                if total_surveys < 3:
                    logger.debug(f"Agente: {total_surveys} opiniones — esperando más datos")
                    await asyncio.sleep(120)  # Revisa cada 2 min si hay pocos datos
                    continue

                # ── ¿Ya se hizo un análisis reciente? ──────────
                last_action = (
                    db.query(AgentAction)
                    .order_by(AgentAction.created_at.desc())
                    .first()
                )
                if last_action:
                    # No analizar si ya se hizo hace menos de 10 minutos
                    age = datetime.utcnow() - last_action.created_at
                    if age < timedelta(minutes=10):
                        logger.debug(f"Agente: último análisis hace {age} — esperando")
                        await asyncio.sleep(60)
                        continue

                # ── ¿Hay opiniones nuevas desde el último análisis? ──
                new_surveys = total_surveys
                if last_action:
                    new_surveys = (
                        db.query(SurveyResponse)
                        .filter(SurveyResponse.created_at > last_action.created_at)
                        .count()
                    )
                    if new_surveys < 2:
                        logger.debug(f"Agente: solo {new_surveys} opiniones nuevas — esperando")
                        await asyncio.sleep(120)
                        continue

                # ── Si hubo muchos fallos consecutivos, esperar más ──
                if consecutive_failures >= 3:
                    wait = min(600, 120 * consecutive_failures)
                    logger.warning(f"Agente: {consecutive_failures} fallos consecutivos, esperando {wait}s")
                    await asyncio.sleep(wait)
                    consecutive_failures = 0  # Reset para reintentar

                # ═══ EJECUTAR ANÁLISIS PROACTIVO ═══
                logger.info(f"Agente: ejecutando analisis proactivo ({new_surveys} opiniones nuevas)")
                
                analysis = await run_proactive_analysis(db)
                if not analysis:
                    consecutive_failures += 1
                    await asyncio.sleep(120)
                    continue

                consecutive_failures = 0  # Éxito → resetear

                # Guardar acción del agente
                action = AgentAction(
                    action_type="proactive_analysis",
                    trigger=f"{new_surveys} nuevas opiniones de {total_surveys} totales",
                    analysis=json.dumps(analysis, ensure_ascii=False, default=str),
                    recommendation=analysis.get("diagnostico", ""),
                    data=analysis,
                    status="sent",
                    notified=True,
                )
                db.add(action)

                # ═══ PIPELINE CREATIVO: Brief → Campaña → Ad Copies ═══
                creative_result = await _generate_creative_materials(db, analysis)
                campaign = creative_result.get("campaign")
                copies = creative_result.get("copies", [])

                # Guardar KPIs
                metrics = [
                    ("sentimiento_promedio", analysis.get("confianza", 0), "score", "satisfaction"),
                    ("prioridad_alerta", {"alta": 3, "media": 2, "baja": 1}.get(analysis.get("prioridad", "media"), 2), "nivel", "alerts"),
                ]
                for name, value, unit, cat in metrics:
                    kpi = KPIMetric(
                        metric_name=name,
                        metric_value=float(value),
                        metric_unit=unit,
                        category=cat,
                        source="agent_proactive",
                    )
                    db.add(kpi)

                db.commit()

                # ═══ ENVIAR AL DUEÑO POR TELEGRAM ═══
                images = creative_result.get("images", [])
                precios_aplicados = creative_result.get("precios_aplicados", [])
                report = _format_agent_report(analysis, copies, images, precios_aplicados)
                await _send_to_owner(report)

                # Enviar imágenes generadas como fotos
                await _send_images_to_owner(images)

                logger.info("Agente: analisis + imagenes enviados al dueno")

            finally:
                db.close()

        except Exception as e:
            logger.error(f"Agente proactivo error: {e}")

        # Esperar antes del próximo ciclo
        await asyncio.sleep(180)  # Cada 3 minutos


async def stop_agent():
    """Detiene el loop del agente."""
    global _agent_running
    _agent_running = False
    logger.info("Agente proactivo: DETENIDO")


# ═════════════════════════════════════════════════════════
#  EJECUCIÓN MANUAL (para cuando el dueño lo pide)
# ═════════════════════════════════════════════════════════

async def run_agent_now(db) -> list[str]:
    """
    Ejecuta el agente bajo demanda y retorna el reporte como lista de secciones.
    Usado cuando el dueno lo pide por chat.
    Pipeline completo: Analisis -> Brief Creativo -> Campana LLM -> Ad Copies.
    """
    analysis = await run_proactive_analysis(db)
    if not analysis:
        return ["No hay suficientes datos para generar un analisis proactivo."]

    # Guardar acción
    action = AgentAction(
        action_type="manual_analysis",
        trigger="Solicitado por el dueño",
        analysis=json.dumps(analysis, ensure_ascii=False, default=str),
        recommendation=analysis.get("diagnostico", ""),
        data=analysis,
        status="sent",
        notified=True,
    )
    db.add(action)

    # ═══ PIPELINE CREATIVO: Brief → Campaña → Ad Copies + Imágenes ═══
    creative_result = await _generate_creative_materials(db, analysis)
    copies = creative_result.get("copies", [])
    images = creative_result.get("images", [])
    precios_aplicados = creative_result.get("precios_aplicados", [])

    db.commit()

    # Enviar imágenes al dueño si se pidió manualmente
    await _send_images_to_owner(images)

    return _format_agent_report(analysis, copies, images, precios_aplicados)
