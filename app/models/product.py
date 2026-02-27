"""
Modelo: Productos del negocio con estructura de costos.
Utilidad, insumos y precio real para que el agente
pueda calcular márgenes y sugerir precios óptimos.
"""

from sqlalchemy import Column, Integer, String, Text, DateTime, Float, JSON, Boolean
from sqlalchemy.sql import func
from app.database import Base


class Product(Base):
    """Producto / servicio con desglose de costos."""
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False, index=True)
    description = Column(Text, nullable=True)
    category = Column(String(100), nullable=True)

    # ── Costos ───────────────────────────────────────────
    cost_insumos = Column(Float, default=0.0)       # Costo de insumos / materia prima
    cost_mano_obra = Column(Float, default=0.0)     # Costo de mano de obra
    cost_operativo = Column(Float, default=0.0)     # Costos operativos (luz, renta, etc.)
    cost_total = Column(Float, default=0.0)          # Costo total calculado

    # ── Precio y Margen ──────────────────────────────────
    precio_actual = Column(Float, nullable=False)    # Precio de venta actual
    margen_porcentaje = Column(Float, nullable=True) # Margen calculado (%)
    margen_absoluto = Column(Float, nullable=True)   # Margen en valor absoluto

    # ── Metadata ─────────────────────────────────────────
    unidad = Column(String(50), default="unidad")    # unidad, kg, litro, servicio
    activo = Column(Boolean, default=True)
    metadata_extra = Column(JSON, nullable=True)     # Datos adicionales

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    def calcular_margen(self):
        """Recalcula margen basado en costos y precio."""
        self.cost_total = (
            (self.cost_insumos or 0)
            + (self.cost_mano_obra or 0)
            + (self.cost_operativo or 0)
        )
        if self.precio_actual and self.precio_actual > 0:
            self.margen_absoluto = self.precio_actual - self.cost_total
            self.margen_porcentaje = round(
                (self.margen_absoluto / self.precio_actual) * 100, 2
            )
        else:
            self.margen_absoluto = 0
            self.margen_porcentaje = 0


class AgentAction(Base):
    """Registro de acciones tomadas por el agente proactivo."""
    __tablename__ = "agent_actions"

    id = Column(Integer, primary_key=True, index=True)
    action_type = Column(String(100), nullable=False)   # price_analysis, campaign_auto, alert, etc.
    trigger = Column(Text, nullable=True)               # Qué disparó la acción
    analysis = Column(Text, nullable=True)              # Análisis completo del agente
    recommendation = Column(Text, nullable=True)        # Recomendación concreta
    data = Column(JSON, nullable=True)                  # Datos estructurados (precios sugeridos, etc.)
    status = Column(String(50), default="pending")      # pending, sent, accepted, rejected
    notified = Column(Boolean, default=False)           # ¿Se le envió al dueño?
    created_at = Column(DateTime(timezone=True), server_default=func.now())
