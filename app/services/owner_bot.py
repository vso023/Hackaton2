"""
Bot de Telegram – KELSIER / Owner Bot (Capa de Interfaz de Decisión).

Bot CONVERSACIONAL exclusivo para el dueño del negocio.
NO usa comandos — Kelsier interpreta lo que le escribas y decide qué hacer:
  • "Qué dicen mis clientes?" → Muestra resumen de opiniones
  • "Hazme un análisis" → Análisis profundo con IA
  • "Crea una campaña" → Genera propuesta de marketing
  • "Dame las métricas" → KPIs del negocio
  • Cualquier otra cosa → Chat estratégico libre
"""

import json
import logging
import re
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from app.config import get_settings
from app.database import SessionLocal
from app.models.survey import SurveyResponse
from app.models.conversation import Conversation, Message
from app.models.campaign import Campaign, AdCopy, GeneratedImage
from app.models.analysis import AnalysisResult
from app.models.product import Product, AgentAction
from app.services.llm_service import call_llm, generate_image
from app.services.proactive_agent import run_agent_now
from app.services.creative_agent import generate_ad_copy, generate_campaign_image

logger = logging.getLogger(__name__)

# Estado de confirmaciones pendientes (chat_id → datos del cambio pendiente)
_pending_price_change: dict = {}
settings = get_settings()


def _smart_split(text: str, max_len: int = 4000) -> list[str]:
    """Divide texto largo en fragmentos respetando saltos de línea y palabras."""
    if len(text) <= max_len:
        return [text]

    chunks = []
    remaining = text

    while remaining:
        if len(remaining) <= max_len:
            chunks.append(remaining)
            break

        # Buscar el último salto de línea dentro del límite
        split_pos = remaining.rfind("\n", 0, max_len)
        if split_pos == -1 or split_pos < max_len // 2:
            # Si no hay salto de línea adecuado, buscar último espacio
            split_pos = remaining.rfind(" ", 0, max_len)
        if split_pos == -1 or split_pos < max_len // 2:
            # Último recurso: cortar en el límite
            split_pos = max_len

        chunks.append(remaining[:split_pos].rstrip())
        remaining = remaining[split_pos:].lstrip()

    return chunks

# ── Referencia al bot de clientes (se inyecta desde main.py) ──
_customer_bot_app = None


def set_customer_bot(bot_app):
    """Inyecta referencia al bot de clientes para enviar campañas."""
    global _customer_bot_app
    _customer_bot_app = bot_app
    logger.info("Owner bot: bot de clientes vinculado para broadcasts")


def _is_authorized(chat_id: int) -> bool:
    return str(chat_id) in settings.TELEGRAM_OWNER_CHAT_IDS


def _get_db():
    db = SessionLocal()
    try:
        return db
    except Exception:
        db.close()
        raise


async def _check_auth(update: Update) -> bool:
    if _is_authorized(update.effective_chat.id):
        return True
    await update.message.reply_text(
        f"Acceso restringido\n\n"
        f"Tu Chat ID: {update.effective_chat.id}\n\n"
        "Este bot es exclusivo para el dueño del negocio.\n"
        "Pide al administrador que agregue tu ID.",
    )
    return False


# ═════════════════════════════════════════════════════════
#  CLASIFICADOR DE INTENCIÓN (Gemini)
# ═════════════════════════════════════════════════════════
_INTENT_PROMPT = """Clasifica la intención del siguiente mensaje del dueño de un negocio.
Responde SOLO con una de estas etiquetas (una sola palabra, sin explicación):

- actualizar_precios (quiere APLICAR/EJECUTAR los precios sugeridos, actualizar precios, cambiar precios a los que sugirió el agente, "sí actualiza", "aplica los precios", "hazlo", "cambia los precios", "ponles esos precios", "sí aplica los cambios", "actualiza los precios que me dijiste")
- enviar_campana (quiere ENVIAR/PUBLICAR la campaña a los clientes, difundir, broadcast, "envía la campaña", "manda la campaña", "envía eso a los clientes", "publica la campaña", "compártelo con los clientes", "difunde", "lanza la campaña", "sí envíala", "manda la publicidad")
- agente (quiere que el agente de IA analice todo solo, tome decisiones, haga un análisis completo autónomo, que "tú mismo analices", "analiza y proponme algo", "qué harías tú", "dame tu reporte", "actúa como agente")
- resumen (quiere saber qué dicen los clientes, ver opiniones, feedback, comentarios)
- analisis (quiere un análisis profundo, insights, patrones, tendencias)
- campana (quiere crear/generar una campaña de marketing, publicidad, promoción, anuncio)
- ver_campanas (quiere ver las campañas que ya se generaron, listarlas)
- productos (quiere ver/agregar/modificar/eliminar productos, precios, costos, margenes, "agrega un producto", "quiero agregar", "elimina un producto", "quita el cafe", "borra el croissant")
- kpis (quiere métricas, números, estadísticas, KPIs del negocio)
- chat (pregunta general, conversación, consejo, estrategia, cualquier otra cosa)

MENSAJE: "{text}"
ETIQUETA:"""


async def _classify_intent(text: str) -> str:
    """Clasifica la intención del usuario usando Gemini."""
    try:
        response = await call_llm(
            prompt=_INTENT_PROMPT.format(text=text.replace('"', "'")),
            system_prompt="Responde SOLO con la etiqueta. Una palabra. Sin explicación.",
            temperature=0.0,
            max_tokens=20,
            disable_thinking=True,
        )
        intent = response["content"].strip().lower().replace(".", "")
        # Validar contra intents conocidos
        valid = {"actualizar_precios", "enviar_campana", "agente", "resumen", "analisis", "campana", "ver_campanas", "productos", "kpis", "chat"}
        if intent in valid:
            return intent
        # Buscar si contiene alguno válido
        for v in valid:
            if v in intent:
                return v
        return "chat"
    except Exception as e:
        logger.warning(f"Error clasificando intención: {e}")
        return "chat"


# ═════════════════════════════════════════════════════════
#  ACCIONES (lógica de negocio — reutilizable)
# ═════════════════════════════════════════════════════════

async def _action_resumen(db) -> str:
    """Genera texto de resumen de opiniones de clientes."""
    total = db.query(SurveyResponse).count()
    if total == 0:
        return (
            "Aun no hay opiniones de clientes.\n\n"
            "Comparte el bot de clientes para empezar a recopilar datos."
        )

    recent = (
        db.query(SurveyResponse)
        .order_by(SurveyResponse.created_at.desc())
        .limit(50)
        .all()
    )

    scores = [r.sentiment_score for r in recent if r.sentiment_score is not None]
    avg_sentiment = sum(scores) / len(scores) if scores else 0

    # Terminos
    all_terms = {}
    for r in recent:
        if r.extracted_terms:
            for term in r.extracted_terms:
                all_terms[term] = all_terms.get(term, 0) + 1
    top_terms = sorted(all_terms.items(), key=lambda x: x[1], reverse=True)[:15]
    terms_text = "\n".join([f"  - {t}: {c} veces" for t, c in top_terms]) or "  (sin datos)"

    positivos = len([s for s in scores if s > 0.3])
    negativos = len([s for s in scores if s < -0.3])
    neutros = len(scores) - positivos - negativos

    # Datos enriquecidos del NLP Gemini
    all_categories = {}
    all_aspects = {}
    gemini_count = 0
    for r in recent:
        meta = r.metadata_extra or {}
        if meta.get("nlp_engine") == "gemini":
            gemini_count += 1
        for cat in meta.get("categories", []):
            all_categories[cat] = all_categories.get(cat, 0) + 1
        entities = meta.get("entities", {})
        for asp in entities.get("aspectos", []):
            all_aspects[asp] = all_aspects.get(asp, 0) + 1

    top_cats = sorted(all_categories.items(), key=lambda x: x[1], reverse=True)[:8]
    top_aspects = sorted(all_aspects.items(), key=lambda x: x[1], reverse=True)[:8]
    cats_text = ", ".join([f"{c}({n})" for c, n in top_cats]) or "(sin datos)"
    aspects_text = ", ".join([f"{a}({n})" for a, n in top_aspects]) or "(sin datos)"

    ultimos_lines = []
    for r in recent[:5]:
        meta = r.metadata_extra or {}
        summary = meta.get("summary", "")
        label = meta.get("sentiment_label", "")
        if summary:
            ultimos_lines.append(f"  > {summary} [{label}]")
        else:
            txt = r.raw_text[:80] + ("..." if len(r.raw_text) > 80 else "")
            ultimos_lines.append(f'  > "{txt}"')
    ultimos = "\n".join(ultimos_lines)

    if avg_sentiment > 0.3:
        mood = "Generalmente positivo"
    elif avg_sentiment < -0.3:
        mood = "Generalmente negativo"
    else:
        mood = "Mixto / Neutro"

    return (
        f"RESUMEN DE CLIENTES\n"
        f"{'─' * 30}\n\n"
        f"Total opiniones: {total}\n"
        f"Sentimiento promedio: {mood} ({avg_sentiment:+.2f})\n"
        f"  Positivos: {positivos} | Negativos: {negativos} | Neutros: {neutros}\n\n"
        f"CATEGORIAS DETECTADAS:\n  {cats_text}\n\n"
        f"ASPECTOS MENCIONADOS:\n  {aspects_text}\n\n"
        f"KEYWORDS TOP:\n{terms_text}\n\n"
        f"ULTIMAS OPINIONES:\n{ultimos}\n\n"
        f"{gemini_count}/{len(recent)} analizados con Gemini AI"
    )


async def _action_analisis(db) -> str:
    """Ejecuta análisis profundo con IA."""
    total = db.query(SurveyResponse).count()
    if total == 0:
        return "No hay opiniones recopiladas aun para analizar."

    recent = (
        db.query(SurveyResponse)
        .order_by(SurveyResponse.created_at.desc())
        .limit(100)
        .all()
    )

    opinions = "\n".join([
        f"- [Sentimiento: {r.sentiment_score:+.2f}] {r.raw_text}"
        for r in recent
    ])

    all_terms = {}
    for r in recent:
        if r.extracted_terms:
            for term in r.extracted_terms:
                all_terms[term] = all_terms.get(term, 0) + 1
    top_terms = sorted(all_terms.items(), key=lambda x: x[1], reverse=True)[:20]

    prompt = (
        f"Analiza las siguientes {len(recent)} opiniones de clientes recopiladas.\n\n"
        f"PALABRAS CLAVE MÁS FRECUENTES:\n"
        + "\n".join([f"- {t}: {c} menciones" for t, c in top_terms])
        + f"\n\nOPINIONES DE CLIENTES:\n{opinions}\n\n"
        "Genera un análisis estratégico:\n"
        "1. RESUMEN EJECUTIVO (2-3 oraciones)\n"
        "2. PUNTOS FUERTES — Qué valoran los clientes\n"
        "3. PUNTOS DÉBILES — Qué se quejan o piden mejorar\n"
        "4. PATRONES DETECTADOS — Tendencias\n"
        "5. RECOMENDACIONES ACCIONABLES (3-5 acciones concretas)\n\n"
        "Sé directo y específico. Usa los datos reales."
    )

    system = (
        "Eres Kelsier, analista estrategico de marketing. "
        "Analizas opiniones reales de clientes y das insights accionables. "
        "Formato: texto plano limpio, sin emojis. Maximo 500 palabras."
    )

    response = await call_llm(prompt=prompt, system_prompt=system, max_tokens=1500)

    # Guardar análisis
    analysis = AnalysisResult(
        title=f"Análisis Kelsier – {total} opiniones",
        consolidated_context=response["content"],
        frequent_terms=dict(top_terms),
    )
    db.add(analysis)
    db.commit()

    return response["content"]


async def _action_campana(db, user_text: str = "") -> dict:
    """Genera propuesta de campaña de marketing con copy e imagen."""
    last_analysis = (
        db.query(AnalysisResult)
        .order_by(AnalysisResult.created_at.desc())
        .first()
    )
    recent = (
        db.query(SurveyResponse)
        .order_by(SurveyResponse.created_at.desc())
        .limit(50)
        .all()
    )

    if not recent:
        return {
            "text": (
                "No hay datos de clientes para generar una campana.\n"
                "Necesitas recopilar opiniones primero con el bot de clientes."
            ),
            "images": [],
        }

    analysis_context = ""
    if last_analysis:
        analysis_context = f"\nÚLTIMO ANÁLISIS:\n{last_analysis.consolidated_context[:800]}\n"

    all_terms = {}
    scores = []
    for r in recent:
        if r.extracted_terms:
            for term in r.extracted_terms:
                all_terms[term] = all_terms.get(term, 0) + 1
        if r.sentiment_score is not None:
            scores.append(r.sentiment_score)
    top_terms = sorted(all_terms.items(), key=lambda x: x[1], reverse=True)[:15]

    avg_score = sum(scores) / len(scores) if scores else 0
    negativos = [r.raw_text for r in recent if r.sentiment_score and r.sentiment_score < -0.3][:5]
    positivos = [r.raw_text for r in recent if r.sentiment_score and r.sentiment_score > 0.3][:5]

    # Incluir el texto del usuario como contexto adicional
    user_context = ""
    if user_text:
        user_context = f"\nSOLICITUD DEL DUENO: {user_text}\n"

    # Filtrar productos relevantes a las quejas/elogios
    productos_relevantes = []
    all_products = db.query(Product).filter(Product.activo == True).all()
    mentioned_terms = set(t.lower() for t, c in top_terms)
    complaint_text = " ".join(negativos).lower()
    praise_text = " ".join(positivos).lower()
    combined_text = complaint_text + " " + praise_text + " " + user_text.lower()
    for p in all_products:
        p.calcular_margen()
        if any(word in combined_text for word in p.name.lower().split()):
            productos_relevantes.append(p)

    productos_ctx = ""
    if productos_relevantes:
        productos_ctx = "\nPRODUCTOS RELACIONADOS AL PROBLEMA:\n"
        for p in productos_relevantes:
            productos_ctx += (
                f"- {p.name}: costo=${p.cost_total:.2f}, "
                f"precio=${p.precio_actual:.2f}, margen={p.margen_porcentaje:.0f}%\n"
            )

    prompt = (
        f"Basandote en datos reales de {len(recent)} clientes, "
        "genera una PROPUESTA DE CAMPANA DE MARKETING.\n\n"
        f"{user_context}"
        f"PALABRAS CLAVE: {', '.join([t for t, c in top_terms])}\n"
        f"SENTIMIENTO PROMEDIO: {avg_score:+.2f}\n\n"
        f"{productos_ctx}\n"
        f"QUEJAS PRINCIPALES:\n" + "\n".join([f'- "{q[:100]}"' for q in negativos]) + "\n\n"
        f"ELOGIOS PRINCIPALES:\n" + "\n".join([f'- "{p[:100]}"' for p in positivos]) + "\n\n"
        f"{analysis_context}\n"
        "Genera:\n"
        "1. NOMBRE DE LA CAMPANA (creativo)\n"
        "2. OBJETIVO (que problema resuelve)\n"
        "3. PUBLICO OBJETIVO\n"
        "4. MENSAJE PRINCIPAL (slogan/copy)\n"
        "5. CANALES RECOMENDADOS\n"
        "6. ACCIONES CONCRETAS (3-5 pasos)\n"
        "7. METRICAS DE EXITO (KPIs)\n\n"
        "IMPORTANTE: Solo menciona precios de productos directamente relacionados "
        "con el problema que la campana resuelve. No listes todos los precios.\n"
        "Se creativo pero basado en los datos reales."
    )

    system = (
        "Eres Kelsier, estratega de marketing creativo. "
        "Generas campanas basadas en datos reales de clientes. "
        "Formato: texto plano limpio y organizado, sin emojis. Maximo 600 palabras."
    )

    response = await call_llm(prompt=prompt, system_prompt=system, max_tokens=2000)

    campaign = Campaign(
        title=user_text[:100] if user_text else "Campaña Kelsier – Auto",
        strategy=response["content"],
        target_audience="Basado en feedback de clientes",
        channels=["telegram", "redes_sociales"],
        status="draft",
        llm_model_used=response.get("model"),
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)

    # ── Generar Ad Copy ──
    try:
        copies = await generate_ad_copy(
            db=db,
            campaign_id=campaign.id,
            target_platform="telegram",
            tone="persuasivo",
            num_variants=1,
        )
        copy_text = ""
        if copies:
            c = copies[0]
            copy_text = (
                f"\n\nCOPY PUBLICITARIO:\n"
                f"Titulo: {c.headline}\n"
                f"{c.body}\n"
                f"CTA: {c.call_to_action}"
            )
    except Exception as e:
        logger.warning(f"Error generando ad copy: {e}")
        copy_text = ""

    # ── Generar imagen publicitaria ──
    image_data_list = []
    try:
        gen_images = await generate_campaign_image(
            db=db,
            campaign_id=campaign.id,
            num_images=1,
        )
        for img in gen_images:
            if img.image_data_b64:
                image_data_list.append({
                    "b64": img.image_data_b64,
                    "path": img.image_url,
                    "prompt": img.prompt,
                })
            elif img.image_url:
                image_data_list.append({
                    "path": img.image_url,
                    "prompt": img.prompt,
                })
    except Exception as e:
        logger.warning(f"Error generando imagen de campaña: {e}")

    result_text = response["content"] + copy_text + f"\n\nCampana #{campaign.id} guardada como borrador."
    if image_data_list:
        result_text += "\nImagen publicitaria generada."

    return {
        "text": result_text,
        "images": image_data_list,
    }


async def _action_ver_campanas(db) -> str:
    """Lista campañas generadas."""
    campaigns = (
        db.query(Campaign)
        .order_by(Campaign.created_at.desc())
        .limit(5)
        .all()
    )
    if not campaigns:
        return "No hay campanas generadas aun. Pideme que cree una."

    text = "CAMPANAS GENERADAS:\n\n"
    for c in campaigns:
        status_map = {"draft": "[Borrador]", "review": "[Revision]", "approved": "[Aprobada]", "active": "[Activa]", "completed": "[Completada]"}
        status_label = status_map.get(c.status, "[Borrador]")
        desc = (c.strategy or "")[:150]
        text += (
            f"{status_label} #{c.id} -- {c.title}\n"
            f"   {desc}...\n"
            f"   Estado: {c.status}\n\n"
        )
    return text


async def _action_kpis(db) -> str:
    """Métricas del negocio."""
    from app.models.analysis import KPIMetric

    total = db.query(SurveyResponse).count()
    scores = [r.sentiment_score for r in db.query(SurveyResponse).all() if r.sentiment_score is not None]

    avg = sum(scores) / len(scores) if scores else 0
    positivos = len([s for s in scores if s > 0.3])
    negativos = len([s for s in scores if s < -0.3])

    text = (
        f"METRICAS DEL NEGOCIO\n"
        f"{'─' * 30}\n\n"
        f"Total opiniones recopiladas: {total}\n"
        f"Sentimiento promedio: {avg:+.2f}\n"
        f"Opiniones positivas: {positivos} ({positivos*100//max(len(scores),1)}%)\n"
        f"Opiniones negativas: {negativos} ({negativos*100//max(len(scores),1)}%)\n"
        f"Campanas generadas: {db.query(Campaign).count()}\n"
        f"Analisis realizados: {db.query(AnalysisResult).count()}\n"
    )

    # Productos
    products = db.query(Product).filter(Product.activo == True).all()
    if products:
        text += f"\nPRODUCTOS ({len(products)}):\n"
        for p in products:
            p.calcular_margen()
            text += f"  - {p.name}: ${p.precio_actual:.2f} (costo: ${p.cost_total:.2f}, margen: {p.margen_porcentaje:.0f}%)\n"

    # Acciones del agente
    agent_actions = db.query(AgentAction).order_by(AgentAction.created_at.desc()).limit(3).all()
    if agent_actions:
        text += f"\nACCIONES DEL AGENTE:\n"
        for a in agent_actions:
            text += f"  - [{a.action_type}] {a.recommendation[:80]}...\n"

    kpis = db.query(KPIMetric).order_by(KPIMetric.recorded_at.desc()).limit(10).all()
    if kpis:
        text += f"\nKPIs REGISTRADOS:\n"
        for k in kpis:
            text += f"  - {k.metric_name}: {k.metric_value} {k.metric_unit or ''}\n"

    return text


async def _action_actualizar_precios(db) -> str:
    """Aplica los precios sugeridos por el agente a los productos en la BD."""
    # Buscar el último análisis del agente que tenga sugerencias de precios
    last_action = (
        db.query(AgentAction)
        .order_by(AgentAction.created_at.desc())
        .first()
    )
    if not last_action or not last_action.data:
        return (
            "No hay un analisis previo del agente con sugerencias de precios.\n\n"
            "Primero dime \"analiza todo\" o \"actua como agente\" para que genere recomendaciones."
        )

    analysis_data = last_action.data
    precios = analysis_data.get("analisis_precios", {})

    if not precios.get("hay_problema_precio") or not precios.get("productos_afectados"):
        return (
            "El ultimo analisis no incluye sugerencias de precios.\n"
            "Pide un analisis nuevo con \"analiza todo\" para obtener recomendaciones."
        )

    productos_afectados = precios["productos_afectados"]
    actualizados = []
    no_encontrados = []

    for sugerencia in productos_afectados:
        nombre = sugerencia.get("producto", "")
        precio_sugerido = sugerencia.get("precio_sugerido")
        if not nombre or not precio_sugerido:
            continue

        # Buscar producto por nombre (case-insensitive)
        producto = (
            db.query(Product)
            .filter(Product.activo == True)
            .filter(Product.name.ilike(f"%{nombre}%"))
            .first()
        )

        if producto:
            precio_anterior = producto.precio_actual
            producto.precio_actual = float(precio_sugerido)
            producto.calcular_margen()
            actualizados.append({
                "name": producto.name,
                "precio_anterior": precio_anterior,
                "precio_nuevo": producto.precio_actual,
                "margen_nuevo": producto.margen_porcentaje,
            })
        else:
            no_encontrados.append(nombre)

    if not actualizados:
        return (
            "No pude encontrar los productos en la base de datos.\n"
            f"Busque: {', '.join([s.get('producto', '?') for s in productos_afectados])}\n\n"
            "Revisa los nombres con \"muestrame los productos\"."
        )

    # Guardar cambios
    db.commit()

    # Registrar la acción del agente
    action = AgentAction(
        action_type="price_update",
        trigger="Aprobado por el dueño",
        analysis=json.dumps({"actualizados": actualizados}, ensure_ascii=False),
        recommendation=f"Precios actualizados: {len(actualizados)} productos",
        data={"actualizados": actualizados, "no_encontrados": no_encontrados},
        status="executed",
        notified=True,
    )
    db.add(action)
    db.commit()

    # Formatear respuesta
    text = f"PRECIOS ACTUALIZADOS ({len(actualizados)} productos):\n{'─' * 30}\n\n"
    for p in actualizados:
        text += (
            f"{p['name']}:\n"
            f"   ${p['precio_anterior']:.2f} -> ${p['precio_nuevo']:.2f}\n"
            f"   Margen nuevo: {p['margen_nuevo']:.1f}%\n\n"
        )

    if no_encontrados:
        text += f"No encontrados: {', '.join(no_encontrados)}\n\n"

    text += "Los precios ya estan actualizados en la base de datos."
    return text


async def _action_enviar_campana(db) -> str:
    """Envía la última campaña (con copies e imágenes) a todos los clientes."""
    import io
    import base64

    if not _customer_bot_app:
        return (
            "El bot de clientes no esta conectado.\n"
            "No puedo enviar la campana sin el bot de clientes activo."
        )

    # 1. Obtener la ultima campana
    campaign = (
        db.query(Campaign)
        .order_by(Campaign.created_at.desc())
        .first()
    )
    if not campaign:
        return (
            "No hay campanas generadas.\n"
            'Primero dime "analiza todo" para que genere una campana.'
        )

    # 2. Obtener copies de esta campaña
    copies = (
        db.query(AdCopy)
        .filter(AdCopy.campaign_id == campaign.id)
        .all()
    )

    # 3. Obtener imágenes de esta campaña
    images = (
        db.query(GeneratedImage)
        .filter(GeneratedImage.campaign_id == campaign.id)
        .all()
    )

    # 4. Obtener todos los chat IDs únicos de clientes
    customer_records = (
        db.query(SurveyResponse.metadata_extra)
        .filter(SurveyResponse.metadata_extra.isnot(None))
        .all()
    )

    customer_chat_ids = set()
    for record in customer_records:
        meta = record[0] if isinstance(record, tuple) else record.metadata_extra
        if isinstance(meta, dict):
            cid = meta.get("telegram_chat_id")
            if cid:
                customer_chat_ids.add(int(cid))

    if not customer_chat_ids:
        return (
            "No hay clientes registrados en la base de datos.\n"
            "Los clientes deben hablar primero con el bot de clientes para poder recibir campanas."
        )

    # 5. Construir el mensaje de la campana (personalizado por cliente)
    best_copy = copies[0] if copies else None

    def _build_campaign_message(client_name: str) -> str:
        greeting = f"Hola {client_name}," if client_name else "Hola,"
        msg = f"{greeting}\n\nNovedad de Boomerang\n{'─' * 25}\n\n"
        if best_copy:
            msg += (
                f"{best_copy.headline}\n\n"
                f"{best_copy.body}\n\n"
                f"{best_copy.call_to_action}\n"
            )
        else:
            msg += (
                f"{campaign.title}\n\n"
                f"{campaign.strategy[:300]}\n"
            )
        msg += f"\n{'─' * 25}\nQue te parece? Cuentanos tu opinion!"
        return msg

    # 6. Enviar a cada cliente
    sent = 0
    failed = 0
    blocked = 0

    for cid in customer_chat_ids:
        try:
            # Obtener nombre del cliente para personalizar
            try:
                chat_info = await _customer_bot_app.bot.get_chat(cid)
                client_name = chat_info.first_name or ""
            except Exception:
                client_name = ""

            campaign_message = _build_campaign_message(client_name)

            # Enviar imagenes primero
            for img in images:
                b64_data = img.image_data_b64
                img_path = img.image_url

                if b64_data:
                    img_bytes = base64.b64decode(b64_data)
                    photo = io.BytesIO(img_bytes)
                    photo.name = "promo.png"
                    await _customer_bot_app.bot.send_photo(
                        chat_id=cid,
                        photo=photo,
                    )
                elif img_path:
                    import os
                    if os.path.exists(img_path):
                        with open(img_path, "rb") as f:
                            await _customer_bot_app.bot.send_photo(
                                chat_id=cid, photo=f
                            )

            # Enviar mensaje de texto
            await _customer_bot_app.bot.send_message(
                chat_id=cid,
                text=campaign_message,
            )
            sent += 1
        except Exception as e:
            err_msg = str(e).lower()
            if "blocked" in err_msg or "forbidden" in err_msg:
                blocked += 1
            else:
                failed += 1
            logger.warning(f"Error enviando campaña a {cid}: {e}")

    # 7. Actualizar estado de la campaña
    campaign.status = "active"
    db.commit()

    # 8. Registrar acción
    action = AgentAction(
        action_type="campaign_broadcast",
        trigger="Aprobado por el dueño",
        analysis=json.dumps({
            "campaign_id": campaign.id,
            "campaign_title": campaign.title,
            "copies_count": len(copies),
            "images_count": len(images),
            "customers_targeted": len(customer_chat_ids),
            "sent": sent,
            "failed": failed,
            "blocked": blocked,
        }, ensure_ascii=False),
        recommendation=f"Campaña '{campaign.title}' enviada a {sent} clientes",
        status="executed",
        notified=True,
    )
    db.add(action)
    db.commit()

    return (
        f"CAMPANA ENVIADA\n{'=' * 30}\n\n"
        f"Campana: {campaign.title}\n"
        f"Clientes contactados: {sent}/{len(customer_chat_ids)}\n"
        f"{'Imagenes enviadas: ' + str(len(images)) if images else ''}\n"
        f"{'Copy usado: ' + best_copy.headline if best_copy else ''}\n"
        f"{'Fallidos: ' + str(failed) if failed else ''}\n"
        f"{'Bloqueados: ' + str(blocked) if blocked else ''}\n\n"
        f"La campana #{campaign.id} ahora esta ACTIVA.\n"
        "Los clientes la recibiran con las imagenes y el copy publicitario."
    )


async def _action_productos(db, user_text: str) -> str:
    """Ver, agregar o eliminar productos."""
    products = db.query(Product).filter(Product.activo == True).all()

    # ── Usar Gemini para clasificar sub-accion y extraer datos ──
    sub_prompt = f"""El dueno de un negocio escribio: \"{user_text}\"

Clasifica que quiere hacer con los productos y extrae datos si los da.

Responde SOLO con JSON:

Si quiere CAMBIAR EL PRECIO de un producto existente:
{{"accion": "cambiar_precio", "name": "nombre del producto", "nuevo_precio": 0.0}}

Si quiere AGREGAR un producto Y da TODOS los datos necesarios (nombre, al menos un costo, precio):
{{"accion": "agregar", "name": "nombre del producto", "cost_insumos": 0.0, "cost_mano_obra": 0.0, "cost_operativo": 0.0, "precio_actual": 0.0, "category": "categoria"}}

Si quiere AGREGAR pero NO da datos suficientes (solo dice "agregar producto" o solo da el nombre sin costos/precio):
{{"accion": "pedir_datos", "name_parcial": "nombre si lo dio o null"}}

Si quiere ELIMINAR un producto:
{{"accion": "eliminar", "name": "nombre del producto a eliminar"}}

Si solo quiere VER los productos:
{{"accion": "ver"}}

IMPORTANTE: Para agregar necesita dar minimo: nombre, algun costo y precio.
Si falta cualquiera de esos, responde con "pedir_datos".
Si dice "cambia el precio", "pon el precio en", "sube el precio", "baja el precio", "nuevo precio", "precio a $X" → usa "cambiar_precio".
Responde SOLO el JSON."""

    accion = "ver"
    data = {}
    try:
        resp = await call_llm(
            prompt=sub_prompt,
            system_prompt="Responde SOLO JSON valido.",
            temperature=0.0,
            max_tokens=200,
            disable_thinking=True,
        )
        raw = resp["content"].strip()
        if "{" in raw:
            import re as _re
            match = _re.search(r"\{.*\}", raw, _re.DOTALL)
            if match:
                data = json.loads(match.group(0))
                accion = data.get("accion", "ver")
    except Exception:
        pass

    # ── CAMBIAR PRECIO de un producto existente ──
    if accion == "cambiar_precio" and data.get("name") and data.get("nuevo_precio"):
        nombre = data["name"]
        nuevo_precio = float(data["nuevo_precio"])

        producto = (
            db.query(Product)
            .filter(Product.activo == True)
            .filter(Product.name.ilike(f"%{nombre}%"))
            .first()
        )
        if not producto:
            nombres = ", ".join([p.name for p in products]) if products else "(sin productos)"
            return (
                f"No encontre un producto activo con el nombre \"{nombre}\".\n\n"
                f"Productos actuales: {nombres}\n\n"
                "Dime el nombre exacto del producto."
            )

        producto.calcular_margen()
        precio_actual = producto.precio_actual
        costo_total = producto.cost_total

        # Calcular margen con el nuevo precio
        if nuevo_precio > 0:
            nuevo_margen = round(((nuevo_precio - costo_total) / nuevo_precio) * 100, 1)
        else:
            nuevo_margen = 0.0

        # ── Evaluar si el cambio es aconsejable ──
        advertencias = []
        es_subida = nuevo_precio > precio_actual

        # 1. Verificar si el agente recomendo un precio diferente recientemente
        last_action = (
            db.query(AgentAction)
            .order_by(AgentAction.created_at.desc())
            .first()
        )
        precio_agente = None
        if last_action and last_action.data:
            precios_ag = last_action.data.get("analisis_precios", {})
            for prod_af in precios_ag.get("productos_afectados", []):
                if prod_af.get("producto", "").lower() in producto.name.lower() or producto.name.lower() in prod_af.get("producto", "").lower():
                    precio_agente = prod_af.get("precio_sugerido")
                    break

        # 2. Margen demasiado bajo
        if nuevo_margen < 20:
            advertencias.append(
                f"El margen seria de solo {nuevo_margen}% (se recomienda minimo 20%). "
                f"Con costo total de ${costo_total:.2f}, podrias estar perdiendo dinero."
            )

        # 3. Margen excesivamente alto (posible rechazo de clientes)
        if nuevo_margen > 70:
            advertencias.append(
                f"El margen seria de {nuevo_margen}%, que es muy alto. "
                "Los clientes podrian percibirlo como caro y dejar de comprarlo."
            )

        # 4. Si es subida y el agente habia sugerido bajar
        if es_subida and precio_agente and nuevo_precio > precio_agente:
            advertencias.append(
                f"El agente habia recomendado un precio de ${precio_agente:.2f} basado en el feedback de los clientes. "
                f"Subir a ${nuevo_precio:.2f} va en contra de esa recomendacion y podria empeorar la percepcion."
            )

        # 5. Si hay quejas de precio recientes y quiere subir
        if es_subida and last_action and last_action.data:
            problemas = last_action.data.get("problemas_por_producto", [])
            for prob in problemas:
                if (prob.get("producto", "").lower() in producto.name.lower() or
                    producto.name.lower() in prob.get("producto", "").lower()):
                    if prob.get("tipo_problema") == "precio":
                        n_clientes = prob.get("num_clientes", 0)
                        advertencias.append(
                            f"Hay {n_clientes} cliente(s) quejandose del precio de {producto.name}. "
                            "Subir el precio podria agravar el problema."
                        )
                        break

        # Guardar como pendiente
        _pending_price_change["data"] = {
            "product_id": producto.id,
            "product_name": producto.name,
            "precio_actual": precio_actual,
            "nuevo_precio": nuevo_precio,
            "nuevo_margen": nuevo_margen,
            "costo_total": costo_total,
        }

        # Construir mensaje
        msg = f"Cambio de precio para {producto.name}:\n\n"
        msg += f"  Precio actual: ${precio_actual:.2f}\n"
        msg += f"  Precio nuevo: ${nuevo_precio:.2f} ({'subida' if es_subida else 'bajada'})\n"
        msg += f"  Costo total: ${costo_total:.2f}\n"
        msg += f"  Margen actual: {producto.margen_porcentaje:.1f}%\n"
        msg += f"  Margen nuevo: {nuevo_margen:.1f}%\n\n"

        if advertencias:
            msg += "RECOMENDACION: No aconsejo este cambio.\n\n"
            msg += "Motivos:\n"
            for i, adv in enumerate(advertencias, 1):
                msg += f"  {i}. {adv}\n"
            msg += "\nDe todos modos, tu tienes la ultima palabra.\n"
        else:
            msg += "El cambio parece razonable.\n\n"

        msg += 'Responde "si" para confirmar o "no" para cancelar.'
        return msg

    # ── AGREGAR con datos completos ──
    if accion == "agregar" and data.get("name"):
        name = data["name"]
        cost_i = float(data.get("cost_insumos", 0))
        cost_m = float(data.get("cost_mano_obra", 0))
        cost_o = float(data.get("cost_operativo", 0))
        precio = float(data.get("precio_actual", 0))

        # Validar que al menos tenga precio y algun costo
        if precio <= 0 or (cost_i + cost_m + cost_o) <= 0:
            return (
                f"Quieres agregar \"{name}\" pero faltan datos.\n\n"
                "Necesito esta informacion para registrarlo:\n\n"
                f"  Nombre: {name}\n"
                f"  Costo insumos: ${cost_i:.2f} {'(falta)' if cost_i <= 0 else ''}\n"
                f"  Costo mano de obra: ${cost_m:.2f} {'(falta)' if cost_m <= 0 else ''}\n"
                f"  Costo operativo: ${cost_o:.2f} {'(falta)' if cost_o <= 0 else ''}\n"
                f"  Precio de venta: ${precio:.2f} {'(falta)' if precio <= 0 else ''}\n"
                f"  Categoria: {data.get('category', '?')}\n\n"
                "Ejemplo completo:\n"
                f'  "Agrega {name}, insumos $15, mano de obra $5, operativo $3, precio $45, categoria bebidas"'
            )

        new_prod = Product(
            name=name,
            category=data.get("category", "general"),
            cost_insumos=cost_i,
            cost_mano_obra=cost_m,
            cost_operativo=cost_o,
            precio_actual=precio,
        )
        new_prod.calcular_margen()
        db.add(new_prod)
        db.commit()
        db.refresh(new_prod)
        return (
            f"Producto agregado: {new_prod.name}\n\n"
            f"  Categoria: {new_prod.category}\n"
            f"  Costo insumos: ${new_prod.cost_insumos:.2f}\n"
            f"  Costo mano obra: ${new_prod.cost_mano_obra:.2f}\n"
            f"  Costo operativo: ${new_prod.cost_operativo:.2f}\n"
            f"  Costo total: ${new_prod.cost_total:.2f}\n"
            f"  Precio venta: ${new_prod.precio_actual:.2f}\n"
            f"  Margen: {new_prod.margen_porcentaje:.1f}%\n\n"
            "El agente ahora incluira este producto en sus analisis."
        )

    # ── PEDIR DATOS (quiere agregar pero no dio info suficiente) ──
    if accion == "pedir_datos":
        name_parcial = data.get("name_parcial", "")
        msg = "Para agregar un producto necesito los siguientes datos:\n\n"
        if name_parcial:
            msg += f"  Nombre: {name_parcial}\n"
        else:
            msg += "  Nombre: (por definir)\n"
        msg += (
            "  Costo de insumos: $?\n"
            "  Costo de mano de obra: $?\n"
            "  Costo operativo: $?\n"
            "  Precio de venta: $?\n"
            "  Categoria: ?\n\n"
            "Enviamelo asi:\n"
        )
        if name_parcial:
            msg += f'  "Agrega {name_parcial}, insumos $15, mano de obra $5, operativo $3, precio $45, categoria bebidas"'
        else:
            msg += '  "Agrega Cafe Latte, insumos $15, mano de obra $5, operativo $3, precio $45, categoria bebidas"'
        return msg

    # ── ELIMINAR producto ──
    if accion == "eliminar" and data.get("name"):
        nombre = data["name"]
        producto = (
            db.query(Product)
            .filter(Product.activo == True)
            .filter(Product.name.ilike(f"%{nombre}%"))
            .first()
        )
        if not producto:
            nombres = ", ".join([p.name for p in products]) if products else "(sin productos)"
            return (
                f"No encontre un producto activo con el nombre \"{nombre}\".\n\n"
                f"Productos actuales: {nombres}\n\n"
                "Dime el nombre exacto del producto que quieres eliminar."
            )

        prod_name = producto.name
        prod_precio = producto.precio_actual
        producto.activo = False
        db.commit()
        return (
            f"Producto eliminado: {prod_name} (${prod_precio:.2f})\n\n"
            "Ya no aparecera en los analisis del agente ni en el catalogo del bot de clientes.\n"
            "Si quieres reactivarlo, dimelo."
        )

    # ── VER productos (default) ──
    if not products:
        return (
            "No hay productos registrados.\n\n"
            "Para que pueda analizar precios y margenes, necesito tus productos.\n"
            "Enviamelos asi:\n"
            '  "Agrega Cafe Latte, insumos $15, mano de obra $5, operativo $3, precio $45, categoria bebidas"\n\n'
            "O si prefieres, dime tus productos con sus costos y yo los registro."
        )

    text = f"PRODUCTOS DEL NEGOCIO ({len(products)}):\n{'=' * 30}\n\n"
    for p in products:
        p.calcular_margen()
        text += (
            f"  {p.name}\n"
            f"   Categoria: {p.category or 'general'}\n"
            f"   Insumos: ${p.cost_insumos:.2f} | MO: ${p.cost_mano_obra:.2f} | Op: ${p.cost_operativo:.2f}\n"
            f"   Costo total: ${p.cost_total:.2f}\n"
            f"   Precio venta: ${p.precio_actual:.2f}\n"
            f"   Margen: {p.margen_porcentaje:.1f}% (${p.margen_absoluto:.2f})\n\n"
        )
    text += (
        "Puedes:\n"
        '  - Agregar: "agrega producto X, insumos $10, MO $5, op $3, precio $30"\n'
        '  - Cambiar precio: "cambia el precio del Cafe Latte a $60"\n'
        '  - Eliminar: "elimina el Cafe Latte"'
    )
    return text


# ═════════════════════════════════════════════════════════
#  CHAT LIBRE ESTRATÉGICO (Kelsier AI con datos reales)
# ═════════════════════════════════════════════════════════

def _build_business_context(db) -> str:
    """Construye el contexto de negocio para chat libre."""
    recent_surveys = db.query(SurveyResponse).order_by(SurveyResponse.created_at.desc()).limit(30).all()
    all_terms = {}
    scores = []
    all_categories = {}
    all_aspects = {}

    for r in recent_surveys:
        if r.extracted_terms:
            for term in r.extracted_terms:
                all_terms[term] = all_terms.get(term, 0) + 1
        if r.sentiment_score is not None:
            scores.append(r.sentiment_score)
        meta = r.metadata_extra or {}
        for cat in meta.get("categories", []):
            all_categories[cat] = all_categories.get(cat, 0) + 1
        entities = meta.get("entities", {})
        for asp in entities.get("aspectos", []):
            all_aspects[asp] = all_aspects.get(asp, 0) + 1

    top_terms = sorted(all_terms.items(), key=lambda x: x[1], reverse=True)[:10]
    top_cats = sorted(all_categories.items(), key=lambda x: x[1], reverse=True)[:6]
    top_aspects = sorted(all_aspects.items(), key=lambda x: x[1], reverse=True)[:6]
    avg_score = sum(scores) / len(scores) if scores else 0

    ctx = (
        f"\n[DATOS DE CLIENTES RECOPILADOS]\n"
        f"Total opiniones: {len(recent_surveys)}\n"
        f"Sentimiento promedio: {avg_score:+.2f}\n"
        f"Palabras clave: {', '.join([f'{t}({c})' for t, c in top_terms])}\n"
        f"Categorías: {', '.join([f'{c}({n})' for c, n in top_cats])}\n"
        f"Aspectos: {', '.join([f'{a}({n})' for a, n in top_aspects])}\n"
    )

    # Últimos 5 comentarios con resumen
    for r in recent_surveys[:5]:
        meta = r.metadata_extra or {}
        summary = meta.get("summary", r.raw_text[:100])
        label = meta.get("sentiment_label", "")
        ctx += f"  - [{label}] {summary}\n"

    latest = db.query(AnalysisResult).order_by(AnalysisResult.created_at.desc()).first()
    if latest:
        ctx += f"\nÚltimo análisis: {(latest.consolidated_context or '')[:400]}\n"

    # Productos
    products = db.query(Product).filter(Product.activo == True).all()
    if products:
        ctx += "\n[PRODUCTOS DEL NEGOCIO]\n"
        for p in products:
            p.calcular_margen()
            ctx += f"  {p.name}: costo=${p.cost_total:.2f} precio=${p.precio_actual:.2f} margen={p.margen_porcentaje:.0f}%\n"

    # Última acción del agente
    last_agent = db.query(AgentAction).order_by(AgentAction.created_at.desc()).first()
    if last_agent:
        ctx += f"\n[ÚLTIMO REPORTE DEL AGENTE]\n{(last_agent.recommendation or '')[:300]}\n"

    return ctx


async def _action_chat(db, user_text: str, chat_id: int) -> str:
    """Chat estratégico libre con Kelsier."""
    # Conversación persistente
    conversation = (
        db.query(Conversation)
        .filter(Conversation.owner_id == f"telegram_{chat_id}")
        .order_by(Conversation.created_at.desc())
        .first()
    )
    if not conversation:
        conversation = Conversation(
            owner_id=f"telegram_{chat_id}",
            title="Conversación Kelsier",
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    user_msg = Message(conversation_id=conversation.id, role="user", content=user_text)
    db.add(user_msg)
    db.commit()

    # Historial
    history = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc())
        .limit(15)
        .all()
    )
    history.reverse()
    history_text = "\n".join(
        [f"{'Dueño' if m.role == 'user' else 'Kelsier'}: {m.content}" for m in history[:-1]]
    )

    business_ctx = _build_business_context(db)

    system = (
        "Eres Kelsier, asistente estrategico de marketing del dueno del negocio.\n"
        "Tienes acceso a datos reales de opiniones de clientes.\n"
        "Ayuda al dueno a interpretar los datos, tomar decisiones y crear estrategias.\n"
        "Se directo, basado en datos, y orientado a la accion.\n"
        "Formato: texto plano limpio, sin emojis. Maximo 400 palabras.\n"
        "Si el dueno te saluda o hace una pregunta casual, responde de forma natural y amigable."
    )

    prompt = f"Historial:\n{history_text}\n\n{business_ctx}\n\nDueño: {user_text}\n\nKelsier:"

    response = await call_llm(prompt=prompt, system_prompt=system)

    assistant_msg = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=response["content"],
        model_used=response.get("model"),
        tokens_used=response.get("tokens_used"),
    )
    db.add(assistant_msg)
    db.commit()

    return response["content"]


# ═════════════════════════════════════════════════════════
#  /start — ÚNICO COMANDO QUE SE MANTIENE
# ═════════════════════════════════════════════════════════
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bienvenida Kelsier."""
    chat_id = update.effective_chat.id
    name = update.effective_user.first_name or "Usuario"

    if _is_authorized(chat_id):
        db = _get_db()
        try:
            total = db.query(SurveyResponse).count()
            n_products = db.query(Product).filter(Product.activo == True).count()
            info = f"{total} opiniones | {n_products} productos registrados"
        finally:
            db.close()

        await update.message.reply_text(
            f"Hola {name},\n\n"
            "Soy Kelsier, tu agente autonomo de marketing.\n"
            f"{info}\n\n"
            "SOY UN AGENTE, NO UN CHATBOT:\n"
            "Yo mismo analizo tus datos, detecto problemas,\n"
            "calculo precios optimos y genero campanas.\n"
            "Te escribo proactivamente cuando detecto algo.\n\n"
            "Pero tambien puedes pedirme cosas:\n\n"
            '  > "Analiza todo y dime que harias"\n'
            '  > "Que dicen mis clientes?"\n'
            '  > "Agrega producto X, costo $10, precio $30"\n'
            '  > "Muestrame los productos y margenes"\n'
            '  > "Crea una campana"\n\n'
            "Habla natural. Yo interpreto y actuo.",
        )
    else:
        await update.message.reply_text(
            f"Hola {name}\n\n"
            f"Tu Chat ID: {chat_id}\n\n"
            "Tu ID aun no esta autorizado.\n"
            "Pide al administrador que lo agregue a TELEGRAM_OWNER_CHAT_IDS.",
        )


# ═════════════════════════════════════════════════════════
#  HANDLER PRINCIPAL — ROUTER INTELIGENTE
# ═════════════════════════════════════════════════════════
async def owner_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Handler principal. Interpreta cualquier mensaje y ejecuta la acción:
    1. Clasifica la intención con Gemini (rápido, sin thinking)
    2. Ejecuta la acción correspondiente
    3. Responde al dueño
    """
    if not await _check_auth(update):
        return

    chat_id = update.effective_chat.id
    user_text = update.message.text

    db = _get_db()
    try:
        # ── Verificar si hay un cambio de precio pendiente de confirmacion ──
        if _pending_price_change.get("data"):
            respuesta = user_text.strip().lower()
            # Clasificar si es confirmacion o rechazo
            es_confirmacion = any(w in respuesta for w in [
                "si", "sí", "yes", "ok", "dale", "adelante", "hazlo",
                "confirmo", "confirma", "aplica", "cambialo", "procede"
            ])
            es_rechazo = any(w in respuesta for w in [
                "no", "cancel", "cancela", "dejalo", "olvida", "mejor no",
                "nop", "nel", "negativo"
            ])

            if es_confirmacion:
                pending = _pending_price_change.pop("data")
                producto = db.query(Product).filter(Product.id == pending["product_id"]).first()
                if producto:
                    precio_anterior = producto.precio_actual
                    producto.precio_actual = pending["nuevo_precio"]
                    producto.calcular_margen()
                    db.commit()

                    # Registrar la accion
                    action = AgentAction(
                        action_type="manual_price_update",
                        trigger=f"Cambio manual por el dueno: {producto.name}",
                        analysis=json.dumps({
                            "producto": producto.name,
                            "precio_anterior": precio_anterior,
                            "precio_nuevo": pending["nuevo_precio"],
                        }, ensure_ascii=False),
                        recommendation=f"Precio de {producto.name} cambiado manualmente",
                        data={"producto": producto.name, "precio_anterior": precio_anterior, "precio_nuevo": pending["nuevo_precio"]},
                        status="executed",
                        notified=True,
                    )
                    db.add(action)
                    db.commit()

                    result = (
                        f"Precio actualizado:\n\n"
                        f"  {producto.name}\n"
                        f"  ${precio_anterior:.2f} -> ${producto.precio_actual:.2f}\n"
                        f"  Margen: {producto.margen_porcentaje:.1f}%\n\n"
                        "El cambio ya esta aplicado."
                    )
                else:
                    result = "No encontre el producto. Puede que haya sido eliminado."
                await update.message.reply_text(result)
                return

            elif es_rechazo:
                pending = _pending_price_change.pop("data")
                result = (
                    f"Cambio cancelado. {pending['product_name']} se queda en "
                    f"${pending['precio_actual']:.2f}.\n\nBuena decision si habia advertencias."
                )
                await update.message.reply_text(result)
                return
            # Si no es ni si ni no, limpiar pendiente y continuar con intent normal
            _pending_price_change.pop("data", None)

        # 1. Clasificar intención
        intent = await _classify_intent(user_text)
        logger.info(f"Owner intent: '{user_text[:50]}' → {intent}")

        # 2. Ejecutar acción según intención
        if intent == "actualizar_precios":
            await update.message.reply_text(
                "Aplicando los precios sugeridos a la base de datos..."
            )
            await update.message.chat.send_action("typing")
            result = await _action_actualizar_precios(db)

        elif intent == "enviar_campana":
            await update.message.reply_text(
                "Preparando envio de campana a todos los clientes...\n"
                "Esto puede tomar unos segundos."
            )
            await update.message.chat.send_action("typing")
            result = await _action_enviar_campana(db)

        elif intent == "agente":
            await update.message.reply_text(
                "Activando modo agente autonomo...\n"
                "Analizando feedback + productos + costos + margenes...\n"
                "Esto puede tomar unos segundos."
            )
            await update.message.chat.send_action("typing")
            agent_result = await run_agent_now(db)
            # run_agent_now returns a list of sections
            if isinstance(agent_result, list):
                for section in agent_result:
                    if section.strip():
                        chunks = _smart_split(section, max_len=4000)
                        for chunk in chunks:
                            await update.message.reply_text(chunk)
                result = ""
            else:
                result = agent_result

        elif intent == "resumen":
            await update.message.reply_text("Preparando resumen de clientes...")
            await update.message.chat.send_action("typing")
            result = await _action_resumen(db)

        elif intent == "analisis":
            total = db.query(SurveyResponse).count()
            await update.message.reply_text(
                f"Analizando {total} opiniones con Gemini AI..."
            )
            await update.message.chat.send_action("typing")
            result = await _action_analisis(db)

        elif intent == "campana":
            await update.message.reply_text(
                "Generando propuesta de campana con Gemini AI..."
            )
            await update.message.chat.send_action("typing")
            campaign_result = await _action_campana(db, user_text)
            # Enviar imágenes primero si las hay
            if campaign_result.get("images"):
                import io as _io
                import base64 as _b64
                for img_data in campaign_result["images"]:
                    try:
                        if img_data.get("b64"):
                            img_bytes = _b64.b64decode(img_data["b64"])
                            photo = _io.BytesIO(img_bytes)
                            photo.name = "campana.png"
                            await update.message.reply_photo(
                                photo=photo,
                                caption="Imagen publicitaria generada para la campana",
                            )
                        elif img_data.get("path"):
                            import os as _os
                            if _os.path.exists(img_data["path"]):
                                with open(img_data["path"], "rb") as f:
                                    await update.message.reply_photo(
                                        photo=f,
                                        caption="Imagen publicitaria generada para la campana",
                                    )
                    except Exception as img_err:
                        logger.warning(f"Error enviando imagen de campaña: {img_err}")
            result = campaign_result.get("text", "")

        elif intent == "ver_campanas":
            result = await _action_ver_campanas(db)

        elif intent == "productos":
            await update.message.chat.send_action("typing")
            result = await _action_productos(db, user_text)

        elif intent == "kpis":
            result = await _action_kpis(db)

        else:  # chat
            await update.message.chat.send_action("typing")
            result = await _action_chat(db, user_text, chat_id)

        # 3. Enviar respuesta (dividir si > 4000 chars respetando saltos de linea)
        if result and len(result) > 4000:
            chunks = _smart_split(result, max_len=4000)
            for chunk in chunks:
                await update.message.reply_text(chunk)
        elif result:
            await update.message.reply_text(result)

    except Exception as e:
        logger.error(f"Error en owner_chat: {e}")
        await update.message.reply_text(f"Error: {str(e)[:200]}")
    finally:
        db.close()


# ═════════════════════════════════════════════════════════
#  CONSTRUCTOR
# ═════════════════════════════════════════════════════════
def create_owner_bot() -> Application | None:
    token = settings.TELEGRAM_OWNER_BOT_TOKEN
    if not token:
        logger.warning("TELEGRAM_OWNER_BOT_TOKEN no configurado — bot Kelsier desactivado.")
        return None

    app = Application.builder().token(token).build()

    # Solo /start como comando — todo lo demás es conversacional
    app.add_handler(CommandHandler("start", cmd_start))

    # Cualquier mensaje → router inteligente
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, owner_chat))

    logger.info("Bot KELSIER (owner) creado — modo conversacional")
    return app
