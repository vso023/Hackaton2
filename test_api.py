"""Script de prueba para verificar que la API funciona correctamente."""
import httpx
import json

base = "http://localhost:8000/api/v1"

# 1. Crear encuestas de prueba
print("=== TEST: Capa de Recoleccion ===")
surveys = [
    {"raw_text": "El servicio fue excelente, muy rapido y amable el personal", "channel": "chatbot"},
    {"raw_text": "Terrible experiencia, muy lento y el producto llego roto", "channel": "chatbot"},
    {"raw_text": "Buena calidad del producto pero el envio fue muy lento", "channel": "web"},
    {"raw_text": "Me encanta la calidad y el servicio, totalmente recomiendo", "channel": "chatbot"},
    {"raw_text": "El producto es malo y caro, no volveria a comprar nunca", "channel": "email"},
]
r = httpx.post(f"{base}/collection/surveys/batch", json={"responses": surveys})
print(f"Batch surveys: {r.status_code}")
data = r.json()
for s in data:
    print(f"  ID:{s['id']} sentiment:{s['sentiment_score']} terms:{s['extracted_terms'][:3]}")

# 2. Terminos frecuentes
r2 = httpx.get(f"{base}/collection/nlp/frequent-terms?min_freq=2")
print(f"\nTerminos frecuentes: {json.dumps(r2.json(), indent=2, ensure_ascii=False)}")

# 3. Analisis
print("\n=== TEST: Capa de Analisis Agentico ===")
r3 = httpx.post(f"{base}/analysis/run", json={"title": "Analisis Q1 2026"}, timeout=30)
print(f"Analisis: {r3.status_code}")
analysis = r3.json()
print(f"  Contexto: {analysis['consolidated_context'][:150]}...")

# 4. ERP mock
r4 = httpx.post(f"{base}/analysis/erp/query", json={"data_type": "sales"})
print(f"\nERP Sales: {json.dumps(r4.json(), indent=2, ensure_ascii=False)}")

# 5. Campana creativa
print("\n=== TEST: Capa de Generacion Creativa ===")
r5 = httpx.post(
    f"{base}/creative/campaigns",
    json={
        "title": "Campana Verano 2026",
        "analysis_id": analysis["id"],
        "target_audience": "Jovenes 18-35",
        "channels": ["instagram", "tiktok"],
        "tone": "juvenil",
    },
    timeout=30,
)
print(f"Campana: {r5.status_code}")
campaign = r5.json()
print(f"  Estrategia: {campaign['strategy'][:150]}...")

# 6. Chatbot estrategico
print("\n=== TEST: Capa de Interfaz de Decision (Kelsier) ===")
r6 = httpx.post(
    f"{base}/decision/conversations",
    json={
        "owner_id": "kelsier-001",
        "title": "Revision estrategica mensual",
        "initial_message": "Quiero revisar como van las ventas y que campanas me recomiendas para el proximo mes.",
    },
    timeout=30,
)
print(f"Conversacion: {r6.status_code}")
chat = r6.json()
print(f"  Kelsier: {chat['assistant_message']['content'][:200]}...")

print("\n=== TODOS LOS ENDPOINTS FUNCIONANDO ===")
