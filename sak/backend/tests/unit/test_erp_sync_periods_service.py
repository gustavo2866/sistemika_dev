from datetime import date
import pytest
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.services import erp_sync_periods_service as service


def test_operational_period_is_local_and_does_not_infer_range(db_session, monkeypatch):
    import psycopg
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: pytest.fail("No debe acceder a ERP"))
    db_session.add_all([ErpCashPeriodo(fecha_periodo=date(2026,10,1), estado="EN_CIERRE"),
                        ErpCashPeriodo(fecha_periodo=date(2026,11,1), estado="ABIERTO")])
    db_session.commit()
    assert service.get_available_sync_periods(db_session, "2026-10") == {
        "periodo_desde":"2026-10", "periodo_hasta":"2026-10", "periodos":["2026-10"]}


def test_invalid_start_does_not_access_data():
    with pytest.raises(ValueError):
        service.get_available_sync_periods(None, "2026-13")
