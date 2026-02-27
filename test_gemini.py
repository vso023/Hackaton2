"""
Test completo del pipeline Marketing-Insight Loop con Gemini AI.
"""
import httpx
import json
import time

BASE = "http://localhost:8000/api/v1"

def separator(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")

# ── 1. CAPA DE RECOLECCIÓN ───────────────────────────────
separator("CAPA 1: RECOLECCION - Chatbot Consumidor")

surveys = [
    {"raw_text": "El servicio fue excelente, me atendieron rápido y con mucha amabilidad", "channel": "chatbot"},
    {"raw_text": "Terrible experiencia, el producto llegó roto y nadie me dio solución", "channel": "chatbot"},
    {"raw_text": "Buena calidad del producto pero el envío tardó demasiado", "channel": "web"},
    {"raw_text": "Me encanta la tienda, siempre encuentro lo que busco a buen precio", "channel": "chatbot"},
    {"raw_text": "El producto es caro para la calidad que ofrece, no lo recomiendo", "channel": "email"},
    {"raw_text": "Excelente atención al cliente, resolvieron mi problema muy rápido", "channel": "chatbot"},
    {"raw_text": "La calidad ha bajado mucho últimamente, muy decepcionado", "channel": "web"},
]

r = httpx.post(f"{BASE}/collection/surveys/batch", json={"responses": surveys}, timeout=15)
print(f"Encuestas creadas: {r.status_code}")
for s in r.json():
    print(f"  ID:{s['id']} | sentiment:{s['sentiment_score']:+.2f} | {s['raw_text'][:50]}...")

r2 = httpx.get(f"{BASE}/collection/nlp/frequent-terms?min_freq=2", timeout=10)
print(f"\nTerminos frecuentes: {json.dumps(r2.json()['frequent_terms'], indent=2, ensure_ascii=False)}")

# ── 2. CAPA DE ANÁLISIS AGÉNTICO ────────────────────────
separator("CAPA 2: ANALISIS AGENTICO - Agente Analista (Gemini)")

r3 = httpx.post(
    f"{BASE}/analysis/run",
    json={"title": "Analisis Q1 2026 - Satisfaccion del Cliente"},
    timeout=60,
)
print(f"Analisis ejecutado: {r3.status_code}")
analysis = r3.json()
print(f"  Titulo: {analysis['title']}")
print(f"  Contexto consolidado (primeros 500 chars):")
print(f"  {analysis['consolidated_context'][:500]}...")

# KPIs
r4 = httpx.get(f"{BASE}/analysis/kpis?analysis_id={analysis['id']}", timeout=10)
print(f"\nKPIs calculados:")
for k in r4.json():
    print(f"  {k['metric_name']}: {k['metric_value']} ({k['category']})")

# ERP
r5 = httpx.post(f"{BASE}/analysis/erp/query", json={"data_type": "sales"}, timeout=10)
print(f"\nDatos ERP (ventas): {json.dumps(r5.json()['data'], indent=2)}")

# ── 3. CAPA DE GENERACIÓN CREATIVA ──────────────────────
separator("CAPA 3: GENERACION CREATIVA - Agente Marketing (Gemini)")

r6 = httpx.post(
    f"{BASE}/creative/campaigns",
    json={
        "title": "Campaña Recuperacion de Confianza Q2 2026",
        "analysis_id": analysis["id"],
        "target_audience": "Clientes insatisfechos con el servicio de envio",
        "channels": ["instagram", "email", "whatsapp"],
        "tone": "empatico y profesional",
    },
    timeout=60,
)
print(f"Campaña creada: {r6.status_code}")
campaign = r6.json()
print(f"  Titulo: {campaign['title']}")
print(f"  Modelo usado: {campaign['llm_model_used']}")
print(f"  Estrategia (primeros 500 chars):")
print(f"  {campaign['strategy'][:500]}...")

# Ad Copy
r7 = httpx.post(
    f"{BASE}/creative/ad-copies",
    json={
        "campaign_id": campaign["id"],
        "target_platform": "instagram",
        "tone": "empatico",
        "num_variants": 2,
    },
    timeout=60,
)
print(f"\nCopies publicitarios: {r7.status_code}")
for c in r7.json():
    print(f"  Variante {c['variant_label']}:")
    print(f"    Headline: {c['headline']}")
    print(f"    Body: {c['body'][:100]}...")
    print(f"    CTA: {c['call_to_action']}")

# ── 4. CAPA DE INTERFAZ DE DECISIÓN ─────────────────────
separator("CAPA 4: INTERFAZ DE DECISION - Kelsier Chatbot (Gemini)")

r8 = httpx.post(
    f"{BASE}/decision/conversations",
    json={
        "owner_id": "kelsier_001",
        "title": "Revision estrategica Q1",
        "initial_message": (
            "Hola Kelsier, acabo de ver que tenemos clientes insatisfechos con los envíos. "
            "¿Qué me recomiendas hacer para recuperar su confianza?"
        ),
    },
    timeout=60,
)
print(f"Conversacion creada: {r8.status_code}")
chat = r8.json()
print(f"  Usuario: {chat['user_message']['content'][:80]}...")
print(f"  Kelsier: {chat['assistant_message']['content'][:500]}...")
print(f"  Modelo: {chat['assistant_message']['model_used']}")

# Segundo mensaje con contexto de campaña
conv_id = chat["user_message"]["conversation_id"]
r9 = httpx.post(
    f"{BASE}/decision/conversations/{conv_id}/messages",
    json={
        "content": "Ya generamos una campaña de recuperación. ¿Puedes revisarla y darme tu opinión?",
        "include_campaign_context": campaign["id"],
    },
    timeout=60,
)
print(f"\n  Follow-up: {r9.status_code}")
chat2 = r9.json()
print(f"  Kelsier: {chat2['assistant_message']['content'][:500]}...")

separator("TODOS LOS ENDPOINTS FUNCIONANDO CON GEMINI AI")
print("  El sistema nervioso (API) está conectando las 4 capas correctamente.")
print("  Documentación interactiva: http://localhost:8000/docs")
