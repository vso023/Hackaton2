"""
Bot de Telegram – CHATBOT CONSUMIDOR (Capa de Recolección).

Bot conversacional que habla con los clientes sobre productos/servicios.
Recopila opiniones de forma natural — precio, calidad, atención, etc.
Todo mensaje se procesa con NLP y se guarda para análisis posterior.

El dueño luego recibe esta información consolidada en el bot Kelsier.
"""

import logging
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

from app.config import get_settings
from app.database import SessionLocal
from app.models.survey import SurveyResponse
from app.models.product import Product
from app.services.nlp_service import process_survey_text, analyze_with_gemini
from app.services.llm_service import call_llm

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Estados de conversación para encuestas ───────────────
SURVEY_RATING, SURVEY_FEEDBACK = range(2)


def _get_db():
    db = SessionLocal()
    try:
        return db
    except Exception:
        db.close()
        raise


# ── Prompt del bot cliente ───────────────────────────────
_CUSTOMER_SYSTEM_BASE = """Eres un asistente amigable de atencion al cliente para la empresa Boomerang.
Tu objetivo es conversar con el cliente de forma natural y recopilar su opinion sobre los productos y servicios.

REGLAS:
- Se amable, cercano y empatico. NO uses emojis.
- Hazle preguntas abiertas sobre su experiencia: que le gusto, que no, si el precio le parecio justo, la calidad del producto, la atencion recibida, etc.
- Si el cliente menciona algo negativo (caro, malo, lento, feo, etc.) muestra empatia y pregunta mas detalles.
- Si el cliente menciona algo positivo (bueno, barato, rapido, excelente, etc.) celebra y pregunta que mas le gusto.
- Intenta obtener feedback concreto: productos especificos, experiencias puntuales, sugerencias.
- NO le digas que estas recopilando datos ni que eres un bot de analisis. Actua como servicio al cliente.
- Responde SIEMPRE en espanol.
- Respuestas cortas (maximo 3-4 oraciones).
- Al final de la conversacion, si el cliente se despide, agradece su tiempo.
- Utiliza el nombre del cliente cuando lo conozcas para personalizar la conversacion.

PRODUCTOS VALIDACION (MUY IMPORTANTE):
- Si el cliente menciona un producto que NO esta en el catalogo de abajo, indicale amablemente que ese producto no esta disponible en Boomerang y muestrale los productos que SI tenemos.
- Si el cliente menciona un producto similar a uno existente, sugierele el correcto.
- Ejemplo: si dice "compre un pastel de vainilla" y no existe, responde algo como: "Mmm, en Boomerang no manejamos pastel de vainilla. Nuestros productos de reposteria son: Pastel de Chocolate, Croissant... Quizas te refieres a alguno de estos?"
"""


def _load_product_catalog() -> str:
    """Carga el catálogo de productos activos de la BD."""
    db = _get_db()
    try:
        products = db.query(Product).filter(Product.activo == True).all()
        if not products:
            return "CATÁLOGO: (sin productos registrados)"

        lines = ["CATÁLOGO DE PRODUCTOS DE BOOMERANG:"]
        for p in products:
            lines.append(
                f"- {p.name} (categoría: {p.category}) — Precio: ${p.precio_actual:.2f}"
            )
        return "\n".join(lines)
    except Exception as e:
        logger.error(f"Error cargando catálogo: {e}")
        return "CATÁLOGO: (error al cargar)"
    finally:
        db.close()


def _get_system_prompt() -> str:
    """Construye el system prompt con el catálogo de productos actual."""
    catalog = _load_product_catalog()
    return f"{_CUSTOMER_SYSTEM_BASE}\n{catalog}\n"


async def _save_feedback(chat_id: int, text: str, channel: str = "telegram_chat"):
    """Procesa con Gemini NLP (fallback a básico) y guarda en BD."""
    # Intentar análisis con Gemini primero, fallback a básico
    try:
        nlp_result = await analyze_with_gemini(text)
    except Exception as e:
        logger.warning(f"Gemini NLP falló, usando básico: {e}")
        nlp_result = process_survey_text(text)

    db = _get_db()
    try:
        survey = SurveyResponse(
            customer_id=f"telegram_{chat_id}",
            channel=channel,
            raw_text=text,
            processed_text=nlp_result["processed_text"],
            language="es",
            sentiment_score=nlp_result["sentiment_score"],
            extracted_terms=nlp_result["extracted_terms"],
            metadata_extra={
                "telegram_chat_id": chat_id,
                "bot": "customer",
                "nlp_engine": nlp_result.get("engine", "unknown"),
                "sentiment_label": nlp_result.get("sentiment_label", ""),
                "categories": nlp_result.get("categories", []),
                "entities": nlp_result.get("entities", {}),
                "summary": nlp_result.get("summary", ""),
                "intent": nlp_result.get("intent", ""),
            },
        )
        db.add(survey)
        db.commit()
    except Exception as e:
        logger.error(f"Error guardando feedback: {e}")
    finally:
        db.close()
    return nlp_result


# ═════════════════════════════════════════════════════════
#  COMANDOS
# ═════════════════════════════════════════════════════════
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bienvenida al cliente."""
    name = update.effective_user.first_name or "Usuario"
    # Limpiar historial de conversacion
    context.user_data["chat_history"] = []
    await update.message.reply_text(
        f"Hola {name},\n\n"
        "Soy el asistente de Boomerang. Me encantaria saber que tal ha sido "
        "tu experiencia con nosotros.\n\n"
        "/encuesta -- Encuesta rapida (1 minuto)\n"
        "O simplemente cuentame que tal te fue, estoy aqui para escucharte.",
    )


async def cmd_ayuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comandos disponibles."""
    await update.message.reply_text(
        "Esto es lo que puedo hacer:\n\n"
        "/encuesta -- Encuesta rapida de satisfaccion\n"
        "/nueva_conversacion -- Empezar de cero\n"
        "/ayuda -- Este mensaje\n\n"
        "O simplemente escribeme, estoy para escucharte.",
    )


async def cmd_mi_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Muestra el chat ID."""
    await update.message.reply_text(
        f"Tu Chat ID: <code>{update.effective_chat.id}</code>",
        parse_mode="HTML",
    )


async def cmd_nueva_conversacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Limpia el historial de conversación."""
    context.user_data["chat_history"] = []
    await update.message.reply_text(
        "Conversacion reiniciada. Cuentame, en que te puedo ayudar?"
    )


# ═════════════════════════════════════════════════════════
#  ENCUESTA RÁPIDA (flujo guiado)
# ═════════════════════════════════════════════════════════
async def cmd_encuesta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Inicia encuesta de satisfacción."""
    keyboard = [["1", "2", "3"], ["4", "5"]]
    await update.message.reply_text(
        "Encuesta rapida\n\n"
        "Como calificarias tu experiencia general?\n"
        "(1 = Muy mala, 5 = Excelente)",
        reply_markup=ReplyKeyboardMarkup(
            keyboard, one_time_keyboard=True, resize_keyboard=True
        ),
    )
    return SURVEY_RATING


async def survey_rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe la calificación."""
    text = update.message.text
    try:
        rating = int(text.replace("⭐", "").replace("*", "").strip())
        if rating < 1 or rating > 5:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Selecciona una calificacion del 1 al 5.")
        return SURVEY_RATING

    context.user_data["rating"] = rating
    await update.message.reply_text(
        "Gracias. Ahora cuentame con mas detalle:\n\n"
        "Que te gusto y que podemos mejorar?",
        reply_markup=ReplyKeyboardRemove(),
    )
    return SURVEY_FEEDBACK


async def survey_feedback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Recibe feedback, procesa y guarda."""
    feedback_text = update.message.text
    rating = context.user_data.get("rating", 3)
    chat_id = update.effective_chat.id

    nlp_result = process_survey_text(feedback_text)

    db = _get_db()
    try:
        survey = SurveyResponse(
            customer_id=f"telegram_{chat_id}",
            channel="telegram_encuesta",
            raw_text=feedback_text,
            processed_text=nlp_result["processed_text"],
            language="es",
            sentiment_score=nlp_result["sentiment_score"],
            extracted_terms=nlp_result["extracted_terms"],
            metadata_extra={
                "telegram_chat_id": chat_id,
                "rating": rating,
                "bot": "customer",
            },
        )
        db.add(survey)
        db.commit()
        db.refresh(survey)
        survey_id = survey.id
    finally:
        db.close()

    score = nlp_result["sentiment_score"]
    if score > 0.3:
        feeling = "Nos alegra"
    elif score < -0.3:
        feeling = "Lamentamos eso"
    else:
        feeling = "Gracias"

    await update.message.reply_text(
        f"{feeling}. Encuesta registrada, muchas gracias por tu tiempo.\n\n"
        "Si quieres contarme algo mas, solo escribeme.",
    )
    return ConversationHandler.END


async def survey_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancela la encuesta."""
    await update.message.reply_text(
        "Encuesta cancelada. Si cambias de opinion, usa /encuesta",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END


# ═════════════════════════════════════════════════════════
#  CHAT CONVERSACIONAL CON IA (mensajes libres)
#  Aquí es donde realmente se recopila la info del cliente
# ═════════════════════════════════════════════════════════
async def customer_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Conversación natural con el cliente.
    - Usa Gemini para responder de forma empática
    - Guarda cada mensaje del cliente con NLP
    - Mantiene historial de conversación en memoria
    """
    chat_id = update.effective_chat.id
    user_text = update.message.text

    # 1. Guardar feedback del cliente en BD (silencioso)
    await _save_feedback(chat_id, user_text)

    # 2. Mantener historial de conversación (en memoria, últimos 10 turnos)
    history = context.user_data.get("chat_history", [])
    history.append({"role": "user", "text": user_text})
    # Limitar a últimos 10 intercambios
    if len(history) > 20:
        history = history[-20:]
    context.user_data["chat_history"] = history

    # 3. Construir prompt con historial
    history_text = "\n".join(
        [f"{'Cliente' if h['role'] == 'user' else 'Asistente'}: {h['text']}" for h in history[:-1]]
    )

    prompt = (
        f"Historial de conversación:\n{history_text}\n\n"
        f"Cliente: {user_text}\n\n"
        "Responde como el asistente de atención al cliente:"
    )

    # 4. Llamar a Gemini (con catálogo de productos actualizado)
    try:
        await update.message.chat.send_action("typing")
        system_prompt = _get_system_prompt()
        llm_response = await call_llm(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.8,
            max_tokens=500,
            disable_thinking=True,
        )
        response_text = llm_response["content"]
    except Exception as e:
        logger.error(f"Error en customer_chat LLM: {e}")
        response_text = (
            "Gracias por compartir eso. Tu opinion es muy importante para nosotros. "
            "Hay algo mas que quieras contarnos?"
        )

    # 5. Guardar respuesta en historial
    history.append({"role": "assistant", "text": response_text})
    context.user_data["chat_history"] = history

    # 6. Enviar respuesta
    await update.message.reply_text(response_text)


# ═════════════════════════════════════════════════════════
#  CONSTRUCTOR
# ═════════════════════════════════════════════════════════
def create_customer_bot() -> Application | None:
    """Crea el bot de clientes. Retorna None si no hay token."""
    token = settings.TELEGRAM_CUSTOMER_BOT_TOKEN
    if not token:
        logger.warning("TELEGRAM_CUSTOMER_BOT_TOKEN no configurado — bot cliente desactivado.")
        return None

    app = Application.builder().token(token).build()

    # Encuestas (ConversationHandler)
    survey_handler = ConversationHandler(
        entry_points=[CommandHandler("encuesta", cmd_encuesta)],
        states={
            SURVEY_RATING: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, survey_rating)
            ],
            SURVEY_FEEDBACK: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, survey_feedback)
            ],
        },
        fallbacks=[CommandHandler("cancelar", survey_cancel)],
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("mi_id", cmd_mi_id))
    app.add_handler(CommandHandler("ayuda", cmd_ayuda))
    app.add_handler(CommandHandler("nueva_conversacion", cmd_nueva_conversacion))
    app.add_handler(survey_handler)

    # Mensajes libres → conversación con IA
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, customer_chat)
    )

    logger.info("Bot CLIENTE creado correctamente")
    return app
