"""
Servicio LLM – Integración con modelos de lenguaje externos.
External Services: Gemini (Google) / GPT-4o / Claude 3.5 / AI Image Models.
"""

import base64
import json
import os
from typing import Optional
from app.config import get_settings

settings = get_settings()

# ── Modelo por defecto basado en las keys disponibles ────
def _default_model() -> str:
    if settings.GEMINI_API_KEY:
        return "gemini-2.5-flash"
    if settings.OPENAI_API_KEY:
        return "gpt-4o"
    if settings.ANTHROPIC_API_KEY:
        return "claude-3-5-sonnet-20241022"
    return "mock"


async def call_llm(
    prompt: str,
    system_prompt: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.7,
    max_tokens: int = 2000,
    disable_thinking: bool = False,
) -> dict:
    """
    Llama al LLM configurado. Prioridad: Gemini → OpenAI → Anthropic → Mock.
    disable_thinking: desactiva el modo "pensamiento" en Gemini 2.5 (para NLP/JSON).
    """
    model = model or _default_model()

    # ── Gemini (prioridad si hay key) ────────────────────
    if settings.GEMINI_API_KEY and (model.startswith("gemini") or model == _default_model()):
        return await _call_gemini(prompt, system_prompt, model, temperature, max_tokens, disable_thinking)
    # ── OpenAI ───────────────────────────────────────────
    elif model.startswith("gpt") and settings.OPENAI_API_KEY:
        return await _call_openai(prompt, system_prompt, model, temperature, max_tokens)
    # ── Anthropic ────────────────────────────────────────
    elif model.startswith("claude") and settings.ANTHROPIC_API_KEY:
        return await _call_anthropic(prompt, system_prompt, model, temperature, max_tokens)
    else:
        return _mock_llm_response(prompt, system_prompt, model)


# ═════════════════════════════════════════════════════════
#  GEMINI (Google Generative AI)
# ═════════════════════════════════════════════════════════
async def _call_gemini(
    prompt: str,
    system_prompt: Optional[str],
    model: str,
    temperature: float,
    max_tokens: int,
    disable_thinking: bool = False,
) -> dict:
    """Llamada real a Google Gemini API (no bloquea el event loop)."""
    try:
        import asyncio
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.GEMINI_API_KEY)

        # Construir contenido
        full_prompt = prompt
        if system_prompt:
            full_prompt = f"{system_prompt}\n\n---\n\n{prompt}"

        # Config base
        config_kwargs = {
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        # Desactivar thinking para tareas de NLP/JSON (evita gastar tokens pensando)
        if disable_thinking:
            config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

        # Ejecutar en thread pool para NO bloquear el event loop asyncio
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=model,
            contents=full_prompt,
            config=types.GenerateContentConfig(**config_kwargs),
        )

        text = response.text or ""
        tokens_used = None
        if response.usage_metadata:
            tokens_used = (
                (response.usage_metadata.prompt_token_count or 0)
                + (response.usage_metadata.candidates_token_count or 0)
            )

        return {
            "content": text,
            "model": model,
            "tokens_used": tokens_used,
        }
    except Exception as e:
        return {"content": f"Error con Gemini: {str(e)}", "model": model, "tokens_used": None}


# ═════════════════════════════════════════════════════════
#  OPENAI
# ═════════════════════════════════════════════════════════
async def _call_openai(
    prompt: str,
    system_prompt: Optional[str],
    model: str,
    temperature: float,
    max_tokens: int,
) -> dict:
    """Llamada real a OpenAI API."""
    try:
        import openai

        client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return {
            "content": response.choices[0].message.content,
            "model": model,
            "tokens_used": response.usage.total_tokens if response.usage else None,
        }
    except Exception as e:
        return {"content": f"Error con OpenAI: {str(e)}", "model": model, "tokens_used": None}


# ═════════════════════════════════════════════════════════
#  ANTHROPIC
# ═════════════════════════════════════════════════════════
async def _call_anthropic(
    prompt: str,
    system_prompt: Optional[str],
    model: str,
    temperature: float,
    max_tokens: int,
) -> dict:
    """Llamada real a Anthropic API."""
    try:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        response = await client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system_prompt or "",
            messages=[{"role": "user", "content": prompt}],
        )
        return {
            "content": response.content[0].text,
            "model": model,
            "tokens_used": response.usage.input_tokens + response.usage.output_tokens,
        }
    except Exception as e:
        return {"content": f"Error con Anthropic: {str(e)}", "model": model, "tokens_used": None}


# ═════════════════════════════════════════════════════════
#  MOCK (desarrollo sin keys)
# ═════════════════════════════════════════════════════════
def _mock_llm_response(prompt: str, system_prompt: Optional[str], model: str) -> dict:
    """Respuesta simulada cuando no hay API keys (modo desarrollo)."""
    return {
        "content": (
            f"[MODO SIMULADO – {model}] "
            f"Respuesta generada para el prompt: '{prompt[:100]}...'. "
            "Configure GEMINI_API_KEY, OPENAI_API_KEY o ANTHROPIC_API_KEY en .env para respuestas reales."
        ),
        "model": f"{model}-mock",
        "tokens_used": 0,
    }


# ═════════════════════════════════════════════════════════
#  GENERACIÓN DE IMÁGENES (Gemini Imagen nativo)
# ═════════════════════════════════════════════════════════

# Directorio para guardar imágenes generadas
IMAGES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "generated_images")
os.makedirs(IMAGES_DIR, exist_ok=True)


async def generate_image(
    prompt: str,
    model: str = "gemini-2.0-flash-exp-image-generation",
    dimensions: str = "1024x1024",
    campaign_id: int = None,
) -> dict:
    """
    Genera imagen REAL usando Gemini Image Generation nativo.
    Guarda el archivo PNG en disco y retorna la ruta.
    """
    if settings.GEMINI_API_KEY:
        return await _generate_gemini_imagen(prompt, campaign_id)
    elif model == "dall-e-3" and settings.OPENAI_API_KEY:
        return await _generate_dalle(prompt, dimensions)
    else:
        return _mock_image_response(prompt, model, dimensions)


async def _generate_gemini_imagen(prompt: str, campaign_id: int = None) -> dict:
    """
    Genera imagen REAL con Gemini 2.0 Flash Image Generation.
    Retorna bytes de la imagen + la guarda en disco.
    """
    try:
        from google import genai
        from google.genai import types
        import time

        client = genai.Client(api_key=settings.GEMINI_API_KEY)

        creative_prompt = (
            f"Generate a professional advertising poster/flyer image for a marketing campaign. "
            f"CRITICAL: The image MUST include bold, readable PROMOTIONAL TEXT overlaid on the image — "
            f"such as the product name, a catchy slogan or headline, a call-to-action (e.g. 'Visit us today!', "
            f"'Try it now!', 'New & Improved!'), and any relevant price or offer. "
            f"Design it as a COMPLETE standalone social media ad that communicates the message "
            f"visually WITHOUT needing any caption text below. Use modern typography, eye-catching "
            f"colors, and professional layout. The text should be large, legible, and well-integrated "
            f"into the design. "
            f"Brief: {prompt}"
        )

        response = client.models.generate_content(
            model="gemini-2.0-flash-exp-image-generation",
            contents=creative_prompt,
            config=types.GenerateContentConfig(
                response_modalities=["TEXT", "IMAGE"]
            ),
        )

        image_bytes = None
        description = ""

        for part in response.candidates[0].content.parts:
            if part.inline_data and part.inline_data.mime_type.startswith("image"):
                image_bytes = part.inline_data.data
            elif part.text:
                description = part.text

        if not image_bytes:
            return {
                "image_url": None,
                "image_path": None,
                "image_b64": None,
                "description": description,
                "model": "gemini-2.0-flash-exp-image-generation",
                "error": "No se generó imagen en la respuesta",
            }

        # Guardar imagen en disco
        timestamp = int(time.time())
        filename = f"campaign_{campaign_id or 'unknown'}_{timestamp}.png"
        filepath = os.path.join(IMAGES_DIR, filename)

        with open(filepath, "wb") as f:
            f.write(image_bytes)

        # Convertir a base64 para envío por Telegram
        image_b64 = base64.b64encode(image_bytes).decode("utf-8")

        return {
            "image_url": filepath,
            "image_path": filepath,
            "image_b64": image_b64,
            "image_bytes": image_bytes,
            "description": description,
            "model": "gemini-2.0-flash-exp-image-generation",
            "filename": filename,
        }
    except Exception as e:
        return {
            "image_url": None,
            "image_path": None,
            "image_b64": None,
            "error": str(e),
            "model": "gemini-2.0-flash-exp-image-generation",
        }


async def _generate_dalle(prompt: str, dimensions: str) -> dict:
    """Generación real con DALL-E 3."""
    try:
        import openai

        client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        response = await client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size=dimensions,
            n=1,
        )
        return {
            "image_url": response.data[0].url,
            "revised_prompt": response.data[0].revised_prompt,
            "model": "dall-e-3",
        }
    except Exception as e:
        return {"image_url": None, "error": str(e), "model": "dall-e-3"}


def _mock_image_response(prompt: str, model: str, dimensions: str) -> dict:
    """Respuesta simulada de generación de imagen."""
    return {
        "image_url": f"https://placeholder.example.com/{dimensions}?text=AI+Generated",
        "revised_prompt": prompt,
        "model": f"{model}-mock",
        "note": "Configure API keys para generación real de imágenes.",
    }
