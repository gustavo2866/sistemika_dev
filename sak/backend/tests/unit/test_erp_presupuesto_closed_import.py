from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import MagicMock

import pytest
from fastapi import UploadFile
from openpyxl import Workbook
from sqlalchemy import text
from sqlmodel import select

from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.presupuesto import ErpPresupuesto
from app.models.proyecto import Proyecto
from app.routers import erp_presupuesto_router as router


def import_file():
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(router.EXPECTED_PRESUPUESTO_IMPORT_HEADERS)
    sheet.append(['123 - Obra', '2026-11', 'Rubro', '5.01.001 - Existente', 3, 200, 50, 999, 999])
    sheet.append(['123 - Obra', '2026-11', 'Rubro', '5.01.003 - Nueva', 0, 100, 0, 999, 999])
    content = BytesIO()
    workbook.save(content)
    content.seek(0)
    return UploadFile(filename='presupuesto.xlsx', file=content)


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['CERRADO', 'ABIERTO', 'EN_CIERRE'])
async def test_import_accepts_closed_period_without_deleting_or_changing_actuals(db_session, monkeypatch, state):
    s = db_session
    s.add_all([Proyecto(id=1, nombre='Obra', centro_costo=123, responsable_id=1),
               Proyecto(id=2, nombre='Otra obra', centro_costo=124, responsable_id=1)])
    s.add_all([ErpCuenta(id=i, nro_cuenta=i, cod_cuenta=f'5.01.{i:03d}', descripcion=f'Cuenta {i}')
               for i in (1, 2, 3)])
    cash_period = ErpCashPeriodo(fecha_periodo=date(2026, 11, 1), estado=state)
    original = ErpPresupuesto(proyecto_id=1, erp_cuenta_id=1, fecha=date(2026, 11, 1),
        egreso=10, real_ingreso=75, real_egreso=60)
    omitted = ErpPresupuesto(proyecto_id=1, erp_cuenta_id=2, fecha=date(2026, 11, 1),
        egreso=80, ingres=30, obreros_cantidad=2, obreros_costo=9, real_egreso=40)
    other = ErpPresupuesto(proyecto_id=2, erp_cuenta_id=1, fecha=date(2026, 11, 1), egreso=700)
    prior = ErpPresupuesto(proyecto_id=1, erp_cuenta_id=1, fecha=date(2026, 10, 1), egreso=900)
    s.add_all([cash_period, original, omitted, other, prior])
    s.commit()
    original_id, omitted_id = original.id, omitted.id
    if state == 'CERRADO':
        # Reproducir las protecciones que disparaban el error en PostgreSQL.
        s.execute(text("""CREATE TRIGGER prevent_budget_delete BEFORE DELETE ON erp_presupuestos
            BEGIN SELECT RAISE(ABORT, 'No borrar datos de un periodo cerrado'); END"""))
        s.execute(text("""CREATE TRIGGER prevent_actuals_update BEFORE UPDATE ON erp_presupuestos
            WHEN NEW.real_ingreso <> OLD.real_ingreso OR NEW.real_egreso <> OLD.real_egreso
            BEGIN SELECT RAISE(ABORT, 'No modificar reales cerrados'); END"""))
    connection = MagicMock()
    monkeypatch.setattr(router.psycopg, 'connect', connection)
    monkeypatch.setattr(router, 'get_dest_url', lambda: 'unused-test-connection')
    sync = MagicMock()
    monkeypatch.setattr(router, 'sync_real_presupuestos', sync)
    result = await router.import_erp_presupuesto_panel_project(periodo='2026-11', proyecto_id=1,
        process=True, file=import_file(), session=s)
    assert result['valid'] and result['processed']
    s.expire_all()
    rows = s.exec(select(ErpPresupuesto).where(ErpPresupuesto.proyecto_id == 1,
        ErpPresupuesto.fecha == date(2026, 11, 1))).all()
    accounts = {row.erp_cuenta_id: row for row in rows}
    assert accounts[1].egreso == 200 and accounts[1].ingres == 50 and accounts[1].obreros_cantidad == 3
    assert accounts[3].egreso == 100
    assert s.get(ErpCashPeriodo, cash_period.id).estado == state
    assert s.get(ErpPresupuesto, other.id).egreso == 700
    assert s.get(ErpPresupuesto, prior.id).egreso == 900
    if state == 'CERRADO':
        assert accounts[1].id == original_id and accounts[2].id == omitted_id
        assert accounts[1].real_ingreso == 75 and accounts[1].real_egreso == 60
        assert accounts[2].real_egreso == 40
        assert accounts[2].egreso == accounts[2].ingres == accounts[2].obreros_cantidad == accounts[2].obreros_costo == 0
        assert accounts[3].real_ingreso == accounts[3].real_egreso == Decimal(0)
        assert result['deleted_rows'] == 0 and result['reales_conservados']
        connection.assert_not_called()
        sync.assert_not_called()
        repeated = await router.import_erp_presupuesto_panel_project(periodo='2026-11', proyecto_id=1,
            process=True, file=import_file(), session=s)
        assert repeated['created_rows'] == repeated['updated_rows'] == repeated['deleted_rows'] == 0
    else:
        assert set(accounts) == {1, 3}
        assert result['deleted_rows'] == 2
        sync.assert_called_once()
