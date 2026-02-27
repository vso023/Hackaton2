"""
Conector ERP/CRM – Capa de Análisis Agéntico.
Abstrae la comunicación con sistemas externos ERP y CRM.
"""

import httpx
from typing import Optional
from datetime import datetime
from app.config import get_settings

settings = get_settings()


async def fetch_erp_data(
    data_type: str,
    filters: Optional[dict] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
) -> dict:
    """
    Consulta datos del ERP externo.
    En producción conecta vía HTTP al sistema ERP real.
    """
    if not settings.ERP_BASE_URL:
        return _mock_erp_data(data_type, filters)

    try:
        params = {"type": data_type}
        if filters:
            params.update(filters)
        if date_from:
            params["date_from"] = date_from.isoformat()
        if date_to:
            params["date_to"] = date_to.isoformat()

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{settings.ERP_BASE_URL}/api/{data_type}",
                params=params,
                headers={"Authorization": f"Bearer {settings.ERP_API_KEY}"},
                timeout=30.0,
            )
            response.raise_for_status()
            return {"source": "erp", "data": response.json()}
    except Exception as e:
        return {"source": "erp", "error": str(e), "data": None}


async def fetch_crm_data(
    data_type: str,
    filters: Optional[dict] = None,
) -> dict:
    """
    Consulta datos del CRM externo.
    """
    if not settings.CRM_BASE_URL:
        return _mock_crm_data(data_type, filters)

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{settings.CRM_BASE_URL}/api/{data_type}",
                params=filters or {},
                headers={"Authorization": f"Bearer {settings.CRM_API_KEY}"},
                timeout=30.0,
            )
            response.raise_for_status()
            return {"source": "crm", "data": response.json()}
    except Exception as e:
        return {"source": "crm", "error": str(e), "data": None}


def _mock_erp_data(data_type: str, filters: Optional[dict] = None) -> dict:
    """Datos simulados del ERP para desarrollo."""
    mock_data = {
        "sales": {
            "total_revenue": 150000.00,
            "transactions": 1250,
            "avg_ticket": 120.00,
            "period": "last_30_days",
            "top_products": [
                {"name": "Producto A", "revenue": 45000},
                {"name": "Producto B", "revenue": 32000},
                {"name": "Producto C", "revenue": 28000},
            ],
        },
        "customers": {
            "total_customers": 3400,
            "new_customers_30d": 180,
            "churn_rate": 0.05,
            "avg_lifetime_value": 850.00,
        },
        "inventory": {
            "total_skus": 450,
            "low_stock_items": 12,
            "avg_turnover_days": 45,
        },
        "invoices": {
            "pending": 34,
            "overdue": 8,
            "total_pending_amount": 25600.00,
        },
    }
    return {
        "source": "erp-mock",
        "data": mock_data.get(data_type, {"message": f"Tipo '{data_type}' no encontrado"}),
        "note": "Datos simulados. Configure ERP_BASE_URL para datos reales.",
    }


def _mock_crm_data(data_type: str, filters: Optional[dict] = None) -> dict:
    """Datos simulados del CRM para desarrollo."""
    mock_data = {
        "leads": {
            "total_leads": 520,
            "qualified_leads": 180,
            "conversion_rate": 0.12,
        },
        "contacts": {
            "total_contacts": 2800,
            "active_contacts": 1900,
            "segments": ["premium", "standard", "basic"],
        },
        "deals": {
            "open_deals": 45,
            "total_pipeline_value": 320000.00,
            "avg_deal_size": 7100.00,
        },
    }
    return {
        "source": "crm-mock",
        "data": mock_data.get(data_type, {"message": f"Tipo '{data_type}' no encontrado"}),
        "note": "Datos simulados. Configure CRM_BASE_URL para datos reales.",
    }
