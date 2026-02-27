"""
Test del pipeline completo:
  Análisis Agéntico → Brief Creativo → Campaña LLM → Ad Copies
"""
import asyncio
import sys
sys.path.insert(0, ".")

from app.database import SessionLocal
from app.services.proactive_agent import run_agent_now


async def main():
    db = SessionLocal()
    try:
        print("🚀 Ejecutando pipeline completo del agente...")
        print("=" * 50)
        report = await run_agent_now(db)
        print(report)
        print("=" * 50)
        print("✅ Pipeline ejecutado exitosamente")
    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
