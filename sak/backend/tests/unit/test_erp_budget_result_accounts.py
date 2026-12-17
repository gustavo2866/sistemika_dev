from datetime import date
from decimal import Decimal

import pytest
from sqlmodel import select

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.presupuesto import ErpPresupuesto
from app.models.erp.rubro import ErpRubro
from app.models.proyecto import Proyecto
from app.services.erp_sync_local_consumers import update_budget


@pytest.mark.parametrize('excluded_type', ['Activo', 'Pasivo', 'Patrimonio', None])
def test_budget_rebuild_excludes_non_results_and_keeps_plan_and_manual_income(db_session, excluded_type):
    s = db_session
    project = Proyecto(nombre='Divisadero', centro_costo=1212, responsable_id=1)
    income_rubro = ErpRubro(nombre='Ingresos')
    s.add_all([project, income_rubro]); s.flush()
    income = ErpCuenta(nro_cuenta=400, descripcion='Ingreso', tipo='Resultado', rubro_id=income_rubro.id)
    works = ErpCuenta(nro_cuenta=500, descripcion='Obra', tipo='Resultado')
    development = ErpCuenta(nro_cuenta=501, descripcion='Desarrollo', tipo='Resultado')
    asset = ErpCuenta(nro_cuenta=100, descripcion='Excluida', tipo=excluded_type)
    s.add_all([income, works, development, asset]); s.flush()
    month = date(2026, 11, 1)
    for number, debit, credit, company in [(400, 0, -1000, 1), (500, 100, 0, 2),
                                           (501, 200, 0, 5), (100, 9000, 0, 5),
                                           (500, 999, 0, 3)]:
        s.add(ErpLibroDiario(empresa_id=company, cuenta_codigo=number, fecha=month,
            periodo_anio=2026, periodo_mes=11, centro_costo='1212', es_obra=True,
            debe=debit, haber=credit))
    saved_asset = ErpPresupuesto(fecha=month, proyecto_id=project.id, erp_cuenta_id=asset.id,
        egreso=123, ingres=456, real_egreso=9000, real_ingreso=25, obreros_cantidad=2)
    manual = ErpPresupuesto(fecha=month, proyecto_id=project.id, erp_cuenta_id=works.id,
        real_ingreso=50, real_egreso=9999)
    future = ErpPresupuesto(fecha=date(2026,12,1), proyecto_id=project.id,
        erp_cuenta_id=asset.id, real_egreso=600)
    s.add_all([saved_asset,manual,future]); s.commit()
    saved_id = saved_asset.id
    for _ in range(2):
        update_budget(s,month)
        rows = s.exec(select(ErpPresupuesto).where(ErpPresupuesto.fecha==month)).all()
        by_account = {r.erp_cuenta_id:r for r in rows}
        assert len(rows)==4
        assert by_account[asset.id].id == saved_id
        assert by_account[asset.id].real_egreso == by_account[asset.id].real_ingreso == 0
        assert by_account[asset.id].egreso == 123 and by_account[asset.id].ingres == 456
        assert by_account[asset.id].obreros_cantidad == 2
        assert by_account[works.id].real_ingreso == 50  # Ingreso manual de gestion.
        assert by_account[works.id].real_egreso == 100
        assert by_account[development.id].real_egreso == 200  # No exige subrubro Obras.
        assert by_account[income.id].real_ingreso == 1000
        assert sum(r.real_egreso for r in rows)==Decimal('300')
        assert s.get(ErpPresupuesto,future.id).real_egreso==600


def test_non_result_with_no_plan_is_removed_and_not_recreated(db_session):
    s=db_session
    project=Proyecto(nombre='Obra',centro_costo=10,responsable_id=1)
    asset=ErpCuenta(nro_cuenta=100,descripcion='Activo',tipo='Activo')
    s.add_all([project,asset]); s.flush()
    month=date(2026,11,1)
    s.add_all([
        ErpLibroDiario(empresa_id=1,cuenta_codigo=100,fecha=month,periodo_anio=2026,
            periodo_mes=11,centro_costo='10',es_obra=True,debe=500),
        ErpPresupuesto(fecha=month,proyecto_id=project.id,erp_cuenta_id=asset.id,real_egreso=500)])
    s.commit()
    update_budget(s,month)
    assert s.exec(select(ErpPresupuesto)).all()==[]
    update_budget(s,month)
    assert s.exec(select(ErpPresupuesto)).all()==[]
