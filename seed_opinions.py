"""Seed: opiniones de clientes + NLP Gemini."""
import asyncio
from app.database import SessionLocal
from app.models.survey import SurveyResponse
from app.services.nlp_service import analyze_with_gemini

OPINIONES = [
    "Me encantó el café latte, tiene un sabor increíble",
    "El croissant está muy caro para lo que es, esperaba más calidad por ese precio",
    "El pastel de chocolate es delicioso pero no vale 85 pesos, muy caro",
    "El servicio es excelente, la atención muy amable",
    "Los precios están muy elevados comparados con la cafetería de al lado",
    "El cappuccino está bueno pero por 52 pesos encuentro mejores opciones",
    "Me encanta el ambiente y el diseño del lugar, muy acogedor",
    "El café americano a 45 pesos es un robo, en otros lados cuesta 25",
    "La calidad del café es buena pero los precios no son competitivos",
    "Recomiendo el pastel, está espectacular, aunque es un poco caro",
]


async def main():
    db = SessionLocal()
    for text in OPINIONES:
        try:
            nlp = await analyze_with_gemini(text)
        except Exception as e:
            print(f"  NLP error: {e}")
            nlp = {"sentiment_score": 0, "extracted_terms": [], "processed_text": text, "engine": "basic"}

        survey = SurveyResponse(
            customer_id="seed_test",
            channel="chatbot",
            raw_text=text,
            processed_text=nlp.get("processed_text", text),
            sentiment_score=nlp.get("sentiment_score", 0),
            extracted_terms=nlp.get("extracted_terms", []),
            metadata_extra={
                "nlp_engine": nlp.get("engine", "basic"),
                "sentiment_label": nlp.get("sentiment_label", ""),
                "categories": nlp.get("categories", []),
                "entities": nlp.get("entities", {}),
                "summary": nlp.get("summary", ""),
                "intent": nlp.get("intent", ""),
                "keywords": nlp.get("extracted_terms", []),
            },
        )
        db.add(survey)
        score = nlp.get("sentiment_score", 0)
        print(f"  [{score:+.2f}] {text[:60]}")

    db.commit()
    total = db.query(SurveyResponse).count()
    print(f"\nTotal: {total} opiniones guardadas")
    db.close()


if __name__ == "__main__":
    asyncio.run(main())
