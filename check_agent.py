"""Check agent actions."""
from app.database import SessionLocal
from app.models.product import AgentAction

db = SessionLocal()
actions = db.query(AgentAction).all()
print(f"Acciones del agente: {len(actions)}")
for a in actions:
    rec = (a.recommendation or "N/A")[:120]
    print(f"  [{a.action_type}] {rec}")
db.close()
