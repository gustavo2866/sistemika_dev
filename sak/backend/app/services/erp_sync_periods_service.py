"""Consulta local del periodo operativo; los CSV determinan el abierto siguiente."""
from sqlmodel import Session
from app.services.erp_actualizacion_csv import periodo
from app.services.erp_cash_sync_period_service import _target_period


def get_available_sync_periods(session: Session, periodo_desde: str) -> dict:
    start = periodo(periodo_desde)
    _target_period(session, start)
    value = f"{start:%Y-%m}"
    return {"periodo_desde": value, "periodo_hasta": value, "periodos": [value]}
