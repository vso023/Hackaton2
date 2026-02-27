# Kelsier - Marketing Insight Loop

Sistema autonomo de marketing impulsado por IA que analiza feedback de clientes en tiempo real, detecta problemas por producto, ajusta precios automaticamente y genera campanas publicitarias completas (texto + imagenes).

## Arquitectura

El sistema se organiza en 4 capas conectadas por una API central (FastAPI):

```
Capa 1: Recoleccion        Capa 2: Analisis Agentivo
(Bot Cliente Telegram)  --> (Agente Proactivo Kelsier)
                                    |
                                    v
Capa 4: Decision            Capa 3: Generacion Creativa
(Bot Owner Telegram)    <-- (Campanas, Ad Copies, Imagenes)
```

### Capa 1 - Recoleccion de Datos
- Bot de Telegram para clientes finales
- Recolecta opiniones, encuestas y feedback conversacional
- Analisis NLP automatico (sentimiento, categorias, entidades, keywords)
- Endpoint: `/api/v1/collection`

### Capa 2 - Analisis Agentivo
- Agente autonomo que ejecuta analisis proactivo periodicamente
- Cruza feedback con datos de productos (costos, precios, margenes)
- Detecta problemas por producto y los clasifica (precio, calidad, servicio, disponibilidad)
- Calcula precios optimos basados en costos reales
- Endpoint: `/api/v1/analysis`

### Capa 3 - Generacion Creativa
- Genera campanas de marketing con LLM (Gemini)
- Crea ad copies para multiples plataformas con variantes A/B
- Genera imagenes publicitarias con IA (Gemini imagen)
- Brief creativo automatizado basado en problemas detectados
- Endpoint: `/api/v1/creative`

### Capa 4 - Interfaz de Decision
- Bot de Telegram para el dueno del negocio (Kelsier)
- Clasificacion de intenciones por IA conversacional
- Aprobacion y envio de campanas a clientes
- Gestion de productos y precios por chat
- Endpoint: `/api/v1/decision`

## Tecnologias

| Componente         | Tecnologia                          |
|--------------------|-------------------------------------|
| Backend / API      | FastAPI + Uvicorn                   |
| Base de Datos      | SQLite + SQLAlchemy ORM             |
| LLM (texto)        | Google Gemini 2.5 Flash             |
| LLM (imagenes)     | Google Gemini 2.0 Flash (imagen)    |
| Bots               | python-telegram-bot                 |
| NLP                | SpaCy (es_core_news_sm) - opcional  |
| Config             | Pydantic Settings + .env            |

## Estructura del Proyecto

```
app/
  main.py               # Servidor FastAPI, lifespan, bots y agente
  config.py              # Variables de entorno y settings
  database.py            # Conexion SQLAlchemy
  models/
    survey.py            # SurveyResponse (opiniones de clientes)
    product.py           # Product, AgentAction
    campaign.py          # Campaign, AdCopy, GeneratedImage
    analysis.py          # AnalysisResult, KPIMetric
    conversation.py      # Conversation, Message
  routers/
    collection.py        # Endpoints capa de recoleccion
    analysis.py          # Endpoints capa de analisis
    creative.py          # Endpoints capa creativa
    decision.py          # Endpoints capa de decision
  schemas/
    survey.py            # Schemas Pydantic para survey
    campaign.py          # Schemas Pydantic para campanas
    analysis.py          # Schemas Pydantic para analisis
    conversation.py      # Schemas Pydantic para conversaciones
  services/
    proactive_agent.py   # Agente autonomo (cerebro del sistema)
    owner_bot.py         # Bot Telegram del dueno (Kelsier)
    customer_bot.py      # Bot Telegram de clientes
    creative_agent.py    # Generacion de campanas, copies e imagenes
    llm_service.py       # Integracion con Gemini / OpenAI / Anthropic
    nlp_service.py       # Pipeline NLP (sentimiento, entidades, etc.)
    analyst_agent.py     # Agente de analisis
    telegram_bot.py      # Utilidades comunes de Telegram
  utils/
    erp_connector.py     # Conector ERP/CRM externo
generated_images/        # Imagenes generadas por IA
```

## Requisitos Previos

- Python 3.11+
- Una API key de Google Gemini
- Dos tokens de bot de Telegram (uno para clientes, otro para el dueno)

## Instalacion

1. Clonar el repositorio:
```bash
git clone <url-del-repositorio>
cd Hackaton2
```

2. Crear entorno virtual e instalar dependencias:
```bash
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux/Mac
pip install -r requirements.txt
```

3. Crear archivo `.env` en la raiz del proyecto:
```env
GEMINI_API_KEY=tu_api_key_de_gemini

TELEGRAM_CUSTOMER_BOT_TOKEN=token_bot_clientes
TELEGRAM_OWNER_BOT_TOKEN=token_bot_kelsier
TELEGRAM_OWNER_CHAT_IDS=["tu_chat_id"]

DATABASE_URL=sqlite:///./marketing_insight.db
```

4. (Opcional) Instalar modelo SpaCy para NLP avanzado:
```bash
pip install spacy
python -m spacy download es_core_news_sm
```

## Ejecucion

Iniciar el servidor (incluye API + ambos bots + agente proactivo):
```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

La documentacion interactiva de la API estara disponible en:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## Flujo del Sistema

1. Los clientes interactuan con el bot de Telegram y dejan opiniones/encuestas
2. El NLP analiza automaticamente cada opinion (sentimiento, categorias, entidades)
3. El agente proactivo revisa periodicamente las opiniones nuevas
4. Cuando detecta un patron relevante:
   - Analiza problemas agrupados por producto
   - Clasifica el tipo de problema (precio, calidad, servicio, disponibilidad)
   - Auto-ajusta precios si detecta problema de precio
   - Genera un brief creativo
   - Crea una campana con ad copies para distintas plataformas
   - Genera imagenes publicitarias con IA
   - Envia todo al dueno como reporte separado por secciones
5. El dueno revisa, aprueba y envia la campana a los clientes desde el chat

## Comandos del Bot del Dueno (Kelsier)

El bot entiende lenguaje natural. Ejemplos:

- "Dame un resumen de clientes" - resumen de feedback
- "Analiza las opiniones" - analisis con IA
- "Activa el agente" - ejecuta el analisis proactivo completo
- "Crea una campana para mejorar ventas" - genera campana con copies e imagenes
- "Envia la campana 3" - envia campana a todos los clientes
- "Actualiza los precios" - aplica precios sugeridos
- "Muestra los productos" - lista de productos y precios
- "Dame los KPIs" - metricas de rendimiento

## Comandos del Bot de Clientes

- `/start` - Iniciar conversacion
- `/encuesta` - Responder encuesta de satisfaccion
- `/ayuda` - Ver comandos disponibles
- Texto libre para dar opiniones sobre productos

## Variables de Entorno

| Variable                      | Descripcion                              | Requerida |
|-------------------------------|------------------------------------------|-----------|
| GEMINI_API_KEY                | API key de Google Gemini                 | Si        |
| TELEGRAM_CUSTOMER_BOT_TOKEN   | Token del bot de clientes                | Si        |
| TELEGRAM_OWNER_BOT_TOKEN      | Token del bot Kelsier (dueno)            | Si        |
| TELEGRAM_OWNER_CHAT_IDS       | Lista JSON de chat IDs autorizados       | Si        |
| DATABASE_URL                  | URL de la base de datos                  | No        |
| OPENAI_API_KEY                | API key de OpenAI (alternativo)          | No        |
| ANTHROPIC_API_KEY             | API key de Anthropic (alternativo)       | No        |
| ERP_BASE_URL                  | URL base del ERP externo                 | No        |
| ERP_API_KEY                   | API key del ERP                          | No        |

## Scripts Auxiliares

| Script              | Descripcion                                         |
|---------------------|-----------------------------------------------------|
| seed_opinions.py    | Carga opiniones de prueba en la base de datos       |
| test_api.py         | Pruebas de los endpoints de la API                  |
| test_gemini.py      | Prueba de conexion con Gemini                       |
| test_nlp.py         | Prueba del pipeline NLP                             |
| test_pipeline.py    | Prueba end-to-end del pipeline completo             |
| check_agent.py      | Verificacion del estado del agente proactivo        |

## Licencia

Proyecto desarrollado para hackathon.
