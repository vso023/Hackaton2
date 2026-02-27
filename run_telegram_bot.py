"""
Ejecutar el bot de Telegram de forma independiente.
Útil para desarrollo y testing del bot sin levantar la API completa.

Uso: python run_telegram_bot.py
"""

import asyncio
import logging
from app.database import init_db
from app.config import get_settings
from app.services.telegram_bot import create_telegram_bot

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def main():
    settings = get_settings()

    if not settings.TELEGRAM_BOT_TOKEN:
        print("❌ Error: TELEGRAM_BOT_TOKEN no está configurado en .env")
        print()
        print("Pasos para configurar:")
        print("1. Abre Telegram y busca @BotFather")
        print("2. Envía /newbot")
        print("3. Sigue las instrucciones para crear tu bot")
        print("4. Copia el token y pégalo en .env:")
        print("   TELEGRAM_BOT_TOKEN=tu_token_aquí")
        print()
        print("5. (Opcional) Para activar modo Kelsier (dueño):")
        print("   - Envía /mi_id al bot para obtener tu chat ID")
        print("   - Agrégalo a .env: TELEGRAM_OWNER_CHAT_IDS=[\"tu_chat_id\"]")
        return

    # Inicializar BD
    init_db()
    print("✔ Base de datos inicializada")

    # Crear y ejecutar bot
    bot = create_telegram_bot()
    if bot:
        print(f"✔ Bot de Telegram iniciando...")
        print(f"  • Chatbot Consumidor: activo para todos los usuarios")
        owner_ids = settings.TELEGRAM_OWNER_CHAT_IDS
        if owner_ids:
            print(f"  • Kelsier (Owner): activo para chat IDs {owner_ids}")
        else:
            print(f"  • Kelsier (Owner): sin IDs configurados")
            print(f"    Envía /mi_id al bot para obtener tu ID y agrégalo a .env")
        print()
        print("Ctrl+C para detener")
        bot.run_polling(drop_pending_updates=True)
    else:
        print("❌ No se pudo crear el bot")


if __name__ == "__main__":
    main()
