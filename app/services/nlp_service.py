"""
Servicio NLP – Procesamiento de Lenguaje Natural.

Dos motores:
  1. Básico (fallback): lexicón + regex – sin llamadas externas.
  2. Gemini (principal): análisis profundo con IA – sentimiento real,
     categorización, extracción de entidades y resumen.
"""

import json
import logging
import re
from collections import Counter
from typing import Optional

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Stopwords en español (fallback sin NLTK) ────────────
_STOPWORDS_ES = {
    "de", "la", "que", "el", "en", "y", "a", "los", "del", "se", "las",
    "por", "un", "para", "con", "no", "una", "su", "al", "lo", "como",
    "más", "pero", "sus", "le", "ya", "o", "este", "sí", "porque",
    "esta", "entre", "cuando", "muy", "sin", "sobre", "también", "me",
    "hasta", "hay", "donde", "quien", "desde", "todo", "nos", "durante",
    "todos", "uno", "les", "ni", "contra", "otros", "ese", "eso",
    "ante", "ellos", "e", "esto", "mí", "antes", "algunos", "qué",
    "unos", "yo", "otro", "otras", "otra", "él", "tanto", "esa",
    "estos", "mucho", "quienes", "nada", "muchos", "cual", "poco",
    "ella", "estar", "estas", "algunas", "algo", "nosotros", "mi",
    "mis", "tú", "te", "ti", "tu", "tus", "ellas", "nosotras",
    "vosotros", "vosotras", "os", "mío", "mía", "míos", "mías",
    "tuyo", "tuya", "tuyos", "tuyas", "suyo", "suya", "suyos", "suyas",
    "nuestro", "nuestra", "nuestros", "nuestras", "vuestro", "vuestra",
    "vuestros", "vuestras", "esos", "esas", "estoy", "estás", "está",
    "estamos", "estáis", "están", "esté", "estés", "estemos", "estéis",
    "estén", "estaré", "estarás", "estará", "estaremos", "estaréis",
    "estarán", "estaría", "estarías", "estaríamos", "estaríais",
    "estarían", "estaba", "estabas", "estábamos", "estabais", "estaban",
    "estuve", "estuviste", "estuvo", "estuvimos", "estuvisteis",
    "estuvieron", "es", "son", "ser", "fue", "era", "sido", "ha", "han",
    "he", "hemos", "tiene", "tienen", "hacer", "hecho", "fue", "fueron",
    "ser", "hay", "ir", "soy", "somos",
}


# ═════════════════════════════════════════════════════════
#  MOTOR BÁSICO (fallback – sin API externas)
# ═════════════════════════════════════════════════════════
def clean_text(text: str) -> str:
    """Limpia texto: minúsculas, elimina puntuación extra y espacios múltiples."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\sáéíóúüñ]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text


def extract_terms(text: str, stopwords: Optional[set] = None) -> list[str]:
    """Extrae términos significativos (sin stopwords, tokens de ≥3 chars)."""
    sw = stopwords or _STOPWORDS_ES
    cleaned = clean_text(text)
    tokens = cleaned.split()
    return [t for t in tokens if t not in sw and len(t) >= 3]


def compute_frequency(terms: list[str]) -> dict[str, int]:
    """Calcula frecuencia de términos."""
    return dict(Counter(terms).most_common())


def get_frequent_terms(
    texts: list[str],
    min_freq: Optional[int] = None,
) -> dict[str, int]:
    """
    Dado un conjunto de textos, extrae términos y devuelve los que superan
    el umbral de frecuencia mínima (Filtro de Frecuencias del diagrama).
    """
    threshold = min_freq or settings.MIN_FREQUENCY_THRESHOLD
    all_terms: list[str] = []
    for text in texts:
        all_terms.extend(extract_terms(text))
    freq = Counter(all_terms)
    return {term: count for term, count in freq.most_common() if count >= threshold}


def simple_sentiment(text: str) -> float:
    """
    Análisis de sentimiento simplificado basado en lexicón.
    Devuelve score entre -1.0 (negativo) y 1.0 (positivo).
    """
    positive_words = {
        "bueno", "excelente", "genial", "fantástico", "increíble", "mejor",
        "encanta", "recomiendo", "satisfecho", "feliz", "perfecto", "rápido",
        "amable", "calidad", "útil", "fácil", "agradable", "bien", "super",
        "maravilloso", "positivo", "contento", "eficiente", "cómodo",
    }
    negative_words = {
        "malo", "terrible", "horrible", "pésimo", "peor", "lento", "caro",
        "difícil", "problema", "error", "queja", "insatisfecho", "molesto",
        "decepcionado", "frustrado", "deficiente", "negativo", "mal",
        "inútil", "incómodo", "tardanza", "falta", "nunca", "roto",
    }
    terms = extract_terms(text)
    if not terms:
        return 0.0
    pos = sum(1 for t in terms if t in positive_words)
    neg = sum(1 for t in terms if t in negative_words)
    total = pos + neg
    if total == 0:
        return 0.0
    return round((pos - neg) / total, 2)


def process_survey_text(text: str) -> dict:
    """
    Pipeline NLP BÁSICO (fallback). Se usa si Gemini falla.
    """
    cleaned = clean_text(text)
    terms = extract_terms(text)
    sentiment = simple_sentiment(text)
    frequency = compute_frequency(terms)
    return {
        "processed_text": cleaned,
        "sentiment_score": sentiment,
        "extracted_terms": terms,
        "frequency": frequency,
        "categories": [],
        "entities": {},
        "summary": cleaned[:100],
        "engine": "basic",
    }


# ═════════════════════════════════════════════════════════
#  MOTOR GEMINI – NLP REAL CON IA
# ═════════════════════════════════════════════════════════
_GEMINI_NLP_PROMPT = """Analiza el siguiente mensaje de un cliente y devuelve un JSON con EXACTAMENTE esta estructura (sin texto adicional, solo el JSON):

{{
  "sentiment_score": <float entre -1.0 y 1.0>,
  "sentiment_label": "<positivo|negativo|neutro|mixto>",
  "categories": ["<categoría1>", "<categoría2>"],
  "keywords": ["<palabra1>", "<palabra2>"],
  "entities": {{
    "productos": ["<producto mencionado>"],
    "aspectos": ["<aspecto: precio|calidad|atencion|envio|diseño|durabilidad|sabor|etc>"],
    "emociones": ["<emoción detectada>"]
  }},
  "summary": "<resumen de 1 oración de lo que dice el cliente>",
  "intent": "<feedback|queja|elogio|pregunta|sugerencia|comparacion>"
}}

CATEGORÍAS VÁLIDAS: precio, calidad, atencion_al_cliente, envio, diseño, variedad, experiencia_compra, recomendacion, producto_especifico, competencia, otro.

REGLAS:
- sentiment_score debe reflejar el sentimiento REAL del texto (no solo palabras sueltas)
- Si el cliente dice algo como "está bien pero caro" → mixto con score levemente negativo
- Si dice "me encantó todo" → positivo con score alto (~0.8-1.0)
- Extrae TODOS los aspectos mencionados, no solo el principal
- keywords: máximo 5, las más relevantes para marketing
- Responde SOLO con el JSON, sin explicaciones

MENSAJE DEL CLIENTE:
"{text}"
"""

_GEMINI_NLP_SYSTEM = (
    "Eres un motor de NLP especializado en análisis de opiniones de clientes en español. "
    "Tu tarea es analizar mensajes y devolver SOLO un JSON estructurado. "
    "Nunca respondas con texto libre, solo JSON válido."
)


async def analyze_with_gemini(text: str) -> dict:
    """
    Análisis NLP profundo usando Gemini.
    Retorna dict con: sentiment_score, sentiment_label, categories,
    keywords, entities, summary, intent + los campos básicos.
    """
    from app.services.llm_service import call_llm

    # Ignorar mensajes muy cortos (saludos, etc.)
    cleaned = clean_text(text)
    if len(cleaned.split()) < 3:
        basic = process_survey_text(text)
        basic["engine"] = "basic_short"
        return basic

    try:
        prompt = _GEMINI_NLP_PROMPT.format(text=text.replace('"', '\\"'))
        response = await call_llm(
            prompt=prompt,
            system_prompt=_GEMINI_NLP_SYSTEM,
            temperature=0.1,  # Baja temperatura para consistencia
            max_tokens=800,
            disable_thinking=True,  # No gastar tokens en razonamiento
        )

        raw = response["content"].strip()

        # Limpiar artefactos de Gemini (```json ... ```, texto antes/después)
        if "```" in raw:
            raw = re.sub(r"^.*?```(?:json)?\s*", "", raw, flags=re.DOTALL)
            raw = re.sub(r"\s*```.*$", "", raw, flags=re.DOTALL)

        # Extraer solo el JSON si hay texto extra alrededor
        json_match = re.search(r"\{.*\}", raw, re.DOTALL)
        if json_match:
            raw = json_match.group(0)

        # Intentar parsear, si falla intentar reparar JSON común
        try:
            analysis = json.loads(raw)
        except json.JSONDecodeError:
            # Intentar reemplazar single quotes por double quotes
            fixed = raw.replace("'", '"')
            # Eliminar trailing commas
            fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
            analysis = json.loads(fixed)

        # Validar campos obligatorios
        result = {
            "processed_text": cleaned,
            "sentiment_score": float(analysis.get("sentiment_score", 0)),
            "sentiment_label": analysis.get("sentiment_label", "neutro"),
            "extracted_terms": analysis.get("keywords", []),
            "categories": analysis.get("categories", []),
            "entities": analysis.get("entities", {}),
            "summary": analysis.get("summary", ""),
            "intent": analysis.get("intent", "feedback"),
            "frequency": compute_frequency(analysis.get("keywords", [])),
            "engine": "gemini",
        }

        # Clampear sentiment_score a [-1, 1]
        result["sentiment_score"] = max(-1.0, min(1.0, result["sentiment_score"]))

        logger.info(
            f"NLP Gemini: sentiment={result['sentiment_score']:+.2f} "
            f"cats={result['categories']} intent={result['intent']}"
        )
        return result

    except (json.JSONDecodeError, KeyError, TypeError) as e:
        logger.warning(f"Gemini NLP parse error: {e} — fallback a básico")
        basic = process_survey_text(text)
        basic["engine"] = "basic_fallback"
        return basic
    except Exception as e:
        logger.error(f"Gemini NLP error: {e} — fallback a básico")
        basic = process_survey_text(text)
        basic["engine"] = "basic_fallback"
        return basic
