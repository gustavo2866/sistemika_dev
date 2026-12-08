from importlib import import_module

from app.models.erp.libro_diario_sync import get_source_connection_kwargs
from app.routers.erp_libro_diario_router import _iter_periods


diario_router_module = import_module("app.routers.erp_libro_diario_router")


def test_get_source_connection_kwargs_uses_conninfo_for_url(monkeypatch):
    for name in (
        "ERP_SOURCE_DB_HOST",
        "ERP_SOURCE_DB_NAME",
        "ERP_SOURCE_DB_USER",
        "NEON_DB_PASSWORD",
        "ERP_SOURCE_DB_PASSWORD",
        "EXTERNAL_NEON_DATABASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(
        "ERP_SOURCE_DATABASE_URL",
        "postgresql+psycopg://user:password@example.com/database?sslmode=require",
    )

    assert get_source_connection_kwargs() == {
        "conninfo": "postgresql://user:password@example.com/database?sslmode=require"
    }


def test_iter_periods_includes_complete_range():
    assert list(_iter_periods("2025-11", "2026-02")) == [
        "202511",
        "202512",
        "202601",
        "202602",
    ]


def test_external_routes_and_legacy_runner_are_retired_without_connecting(monkeypatch):
    from fastapi import HTTPException
    import pytest
    from unittest.mock import MagicMock
    from app.models.erp import libro_diario_sync as sync
    connect = MagicMock()
    monkeypatch.setattr(sync.psycopg, "connect", connect)
    for endpoint in (diario_router_module.sync_erp_libro_diario, diario_router_module.sync_erp_libro_diario_range):
        with pytest.raises(HTTPException) as error:
            endpoint({"periodo": "2026-11"})
        assert error.value.status_code == 410
    with pytest.raises(RuntimeError, match="reemplazada"):
        sync.run_sync("2026-11", 5000, False)
    connect.assert_not_called()


def test_local_budget_still_protects_closed_period(monkeypatch):
    from unittest.mock import MagicMock
    import pytest
    from app.models.erp import libro_diario_sync as sync
    dest = MagicMock()
    cursor = dest.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(None,), ("CERRADO",)]
    with pytest.raises(ValueError, match="debe reabrirse"):
        sync.sync_real_presupuestos(dest, 2026, 8, False)
    dest.commit.assert_not_called()
