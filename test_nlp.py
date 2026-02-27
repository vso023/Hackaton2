"""Quick test to see raw Gemini NLP output."""
import asyncio
from app.config import get_settings

settings = get_settings()

PROMPT = """Analiza este mensaje de un cliente. Responde SOLO con JSON valido.

MENSAJE: "La verdad me encanto el diseno pero siento que por ese precio esperaba mas calidad, la atencion fue buena eso si"

Responde con este formato JSON exacto:
{"sentiment_score": 0.0, "sentiment_label": "neutro", "categories": [], "keywords": [], "entities": {"productos": [], "aspectos": [], "emociones": []}, "summary": "", "intent": "feedback"}"""


async def main():
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=PROMPT,
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=4096,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )

    print("=== response.text ===")
    print(repr(response.text))
    print()
    print("=== Candidates ===")
    for c in response.candidates:
        print(f"  finish_reason: {c.finish_reason}")
        for p in c.content.parts:
            print(f"  part text: {repr(p.text)}")
    print()
    print("=== Usage ===")
    if response.usage_metadata:
        print(f"  prompt_tokens: {response.usage_metadata.prompt_token_count}")
        print(f"  candidates_tokens: {response.usage_metadata.candidates_token_count}")

    # Try parse
    import json, re
    raw = response.text or ""
    if "```" in raw:
        raw = re.sub(r"^.*?```(?:json)?\s*", "", raw, flags=re.DOTALL)
        raw = re.sub(r"\s*```.*$", "", raw, flags=re.DOTALL)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        raw = match.group(0)
    try:
        parsed = json.loads(raw)
        print("\n=== PARSED OK ===")
        for k, v in parsed.items():
            print(f"  {k}: {v}")
    except Exception as e:
        print(f"\n=== PARSE ERROR: {e} ===")
        print(f"Raw: {repr(raw[:500])}")


asyncio.run(main())
