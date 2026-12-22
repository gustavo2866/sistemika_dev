from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException, UploadFile
from openpyxl import Workbook

from app.routers.erp_presupuesto_router import (
    ErpPresupuestoCRUD,
    EXPECTED_PRESUPUESTO_IMPORT_HEADERS,
    PresupuestoRealIncomeRequest,
    _validate_gestion_manual_income,
    erp_presupuesto_crud,
    import_erp_presupuesto_panel_project,
    set_erp_presupuesto_panel_real_income,
)


@pytest.mark.parametrize("value", [Decimal("1"), Decimal("-1"), Decimal("23537393")])
def test_gestion_rejects_nonzero_manual_income(value):
    session = MagicMock()
    session.get.return_value = SimpleNamespace(cod_cuenta="5.01.01.001")
    with pytest.raises(HTTPException) as exc:
        _validate_gestion_manual_income(session, 190, value)
    assert exc.value.status_code == 400
    session.commit.assert_not_called()


def test_gestion_allows_zero_and_other_accounts_manual_income():
    session = MagicMock()
    _validate_gestion_manual_income(session, 190, Decimal(0))
    session.get.assert_not_called()
    session.get.return_value = SimpleNamespace(cod_cuenta="5.01.01.002")
    _validate_gestion_manual_income(session, 191, Decimal(100))


def test_gestion_crud_create_rejects_manual_income():
    session = MagicMock()
    session.get.return_value = SimpleNamespace(cod_cuenta="5.01.01.001")
    with pytest.raises(HTTPException):
        erp_presupuesto_crud.create(session, {"erp_cuenta_id": 190, "real_ingreso": 100})
    session.add.assert_not_called()


def test_gestion_crud_update_rejects_manual_income(monkeypatch):
    session = MagicMock()
    session.get.return_value = SimpleNamespace(cod_cuenta="5.01.01.001")
    current = SimpleNamespace(fecha=date(2026, 6, 1), proyecto_id=14, erp_cuenta_id=190, real_ingreso=0)
    monkeypatch.setattr(ErpPresupuestoCRUD, "get", lambda *args: current)
    with pytest.raises(HTTPException):
        erp_presupuesto_crud.update(session, 1, {"real_ingreso": 100})
    session.add.assert_not_called()


def test_gestion_real_income_endpoint_rejects_manual_income():
    session = MagicMock()
    session.get.side_effect = [SimpleNamespace(deleted_at=None),
                              SimpleNamespace(deleted_at=None, cod_cuenta="5.01.01.001"),
                              SimpleNamespace(cod_cuenta="5.01.01.001")]
    with pytest.raises(HTTPException):
        set_erp_presupuesto_panel_real_income(PresupuestoRealIncomeRequest(
            periodo="2026-06", proyecto_id=14, erp_cuenta_id=190, real_ingreso=100,
        ), session=session)
    session.commit.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("manual_income,valid", [(0, True), (100, False)])
async def test_gestion_excel_import_validates_manual_income(manual_income, valid):
    workbook = Workbook()
    workbook.active.append(EXPECTED_PRESUPUESTO_IMPORT_HEADERS)
    workbook.active.append(["1224 - San Pablo", "2026-06", "Trab Prelim",
                            "5.01.01.001 - Honorarios", 0, 300, 500, manual_income, 300])
    content = BytesIO()
    workbook.save(content)
    content.seek(0)
    session = MagicMock()
    session.get.return_value = SimpleNamespace(deleted_at=None, centro_costo=1224)
    session.exec.return_value.all.return_value = [SimpleNamespace(id=190, cod_cuenta="5.01.01.001")]
    result = await import_erp_presupuesto_panel_project(
        periodo="2026-06", proyecto_id=14, process=False,
        file=UploadFile(filename="presupuesto.xlsx", file=content), session=session,
    )
    assert result["valid"] is valid
    if not valid:
        assert any("no admite ingresos manuales" in error for error in result["errors"])
    session.commit.assert_not_called()
