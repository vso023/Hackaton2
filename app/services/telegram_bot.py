"""
telegram_bot.py – LEGACY WRAPPER.

Este módulo ha sido separado en dos bots independientes:
  • customer_bot.py  → Bot para clientes (encuestas, feedback)
  • owner_bot.py     → Bot Kelsier para el dueño (estrategia, análisis)

Se mantiene por compatibilidad. Importa ambos constructores.
"""

from app.services.customer_bot import create_customer_bot
from app.services.owner_bot import create_owner_bot

__all__ = ["create_customer_bot", "create_owner_bot"]
