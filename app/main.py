"""
Marketing-Insight Loop API – Servidor Central (Sistema Nervioso).

FastAPI server que conecta las 4 capas de la arquitectura:
  1. Capa de Recolección (Input)          → /api/v1/collection  + Telegram Bot Cliente
  2. Capa de Análisis Agéntico            → /api/v1/analysis
  3. Capa de Generación Creativa          → /api/v1/creative
  4. Capa de Interfaz de Decisión         → /api/v1/decision    + Telegram Bot Kelsier
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db
from app.routers import collection, analysis, creative, decision

settings = get_settings()
logger = logging.getLogger(__name__)

# Referencia a la tarea del agente proactivo
_agent_task = None


async def _start_bot(app_state, bot_app, name: str, attr: str):
    """Helper para iniciar un bot de Telegram (polling)."""
    if bot_app is None:
        return
    try:
        await bot_app.initialize()
        await bot_app.start()
        await bot_app.updater.start_polling(drop_pending_updates=True)
        setattr(app_state, attr, bot_app)
        logger.info(f"Bot {name} iniciado (polling)")
    except Exception as e:
        logger.error(f"Bot {name} no pudo iniciar: {e}")


async def _stop_bot(app_state, attr: str, name: str):
    """Helper para detener un bot de Telegram."""
    bot_app = getattr(app_state, attr, None)
    if bot_app:
        await bot_app.updater.stop()
        await bot_app.stop()
        await bot_app.shutdown()
        logger.info(f"Bot {name} detenido")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Inicializa la base de datos, bots y agente proactivo."""
    global _agent_task

    init_db()
    logger.info("Base de datos inicializada")

    # ── Bot 1: CLIENTE (Capa de Recolección) ─────────────
    if settings.TELEGRAM_CUSTOMER_BOT_TOKEN:
        from app.services.customer_bot import create_customer_bot
        customer_app = create_customer_bot()
        await _start_bot(app.state, customer_app, "CLIENTE", "customer_bot")
    else:
        logger.warning("TELEGRAM_CUSTOMER_BOT_TOKEN no configurado - bot cliente desactivado")

    # ── Bot 2: KELSIER / OWNER (Capa de Decisión) ────────
    if settings.TELEGRAM_OWNER_BOT_TOKEN:
        from app.services.owner_bot import create_owner_bot, set_customer_bot
        owner_app = create_owner_bot()
        await _start_bot(app.state, owner_app, "KELSIER", "owner_bot")

        # Inyectar bot de clientes en el owner bot (para enviar campañas)
        customer_bot = getattr(app.state, "customer_bot", None)
        if customer_bot:
            set_customer_bot(customer_bot)
            logger.info("Bot de clientes vinculado al owner bot (broadcast)")

        # ── Agente Proactivo (se vincula al bot Kelsier) ──
        from app.services.proactive_agent import set_owner_bot, agent_loop
        owner_bot = getattr(app.state, "owner_bot", None)
        if owner_bot:
            set_owner_bot(owner_bot)
            _agent_task = asyncio.create_task(agent_loop())
            logger.info("Agente proactivo Kelsier: ACTIVADO")
    else:
        logger.warning("TELEGRAM_OWNER_BOT_TOKEN no configurado - bot Kelsier desactivado")

    logger.info(f"{settings.APP_NAME} v{settings.APP_VERSION} listo")
    yield

    # ── Shutdown ─────────────────────────────────────────
    # Detener agente proactivo
    if _agent_task:
        from app.services.proactive_agent import stop_agent
        await stop_agent()
        _agent_task.cancel()
        logger.info("Agente proactivo detenido")

    await _stop_bot(app.state, "customer_bot", "CLIENTE")
    await _stop_bot(app.state, "owner_bot", "KELSIER")
    logger.info("Servidor detenido")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "API central del sistema Marketing-Insight Loop. "
        "Conecta los agentes de análisis, generación creativa, "
        "recolección de datos y la interfaz de decisión estratégica (Kelsier)."
    ),
    lifespan=lifespan,
)

# ── CORS ─────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers (4 Capas de la Arquitectura) ─────────────────
API_PREFIX = "/api/v1"
app.include_router(collection.router, prefix=API_PREFIX)
app.include_router(analysis.router,   prefix=API_PREFIX)
app.include_router(creative.router,   prefix=API_PREFIX)
app.include_router(decision.router,   prefix=API_PREFIX)


# ── Health Check ─────────────────────────────────────────
@app.get("/", tags=["Health"])
def root():
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "docs": "/docs",
        "layers": {
            "collection": f"{API_PREFIX}/collection",
            "analysis": f"{API_PREFIX}/analysis",
            "creative": f"{API_PREFIX}/creative",
            "decision": f"{API_PREFIX}/decision",
        },
    }


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "healthy"}
