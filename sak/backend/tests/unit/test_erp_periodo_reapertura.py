from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.sql.dml import Update
from sqlmodel import select

from app.models.erp.actualizacion import ErpActualizacion, ErpActualizacionPeriodo
from app.models.erp.cash_diario import ErpCashDiario
from app.models.erp.cash_pendientes_input import ErpCashPendientesInput
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cash_proyectado import ErpCashProyectado
from app.models.erp.cash_saldo import ErpCashSaldo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.empresa import ErpEmpresa
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.presupuesto import ErpPresupuesto
from app.models.erp.rubro import ErpRubro
from app.models.erp.sincronizacion import ErpSincronizacion, ErpSyncArchivo
from app.models.proyecto import Proyecto
from app.services.erp_periodo_reapertura_service import reabrir_periodo
from tests.unit.test_erp_sincronizacion import configured, receive, start  # noqa: F401


MODELS = (ErpCashPeriodo, ErpCashDiario, ErpCashSaldo, ErpLibroDiario, ErpLibroMayor,
          ErpPresupuesto, ErpActualizacionPeriodo, ErpActualizacion, ErpSincronizacion,
          ErpCuenta, ErpEmpresa, ErpRubro, Proyecto, ErpCashPendientesInput,
          ErpSyncArchivo, ErpCashProyectado)


def snapshot(session):
    session.expire_all()
    return {model: [row.model_dump() for row in session.exec(select(model).order_by(model.id))]
            for model in MODELS}


@pytest.fixture
def processed(configured):
    s = configured
    run = start(s, receive(s), close=True)
    assert run.estado == 'COMPLETA', run.error
    project = s.exec(select(Proyecto)).one()
    manual = ErpCuenta(nro_cuenta=600, descripcion='Ingreso manual')
    s.add(manual); s.flush()
    s.add(ErpPresupuesto(fecha=date(2026, 11, 1), proyecto_id=project.id,
        erp_cuenta_id=manual.id, real_ingreso=7, real_egreso=11,
        ingres=80, egreso=90, obreros_cantidad=3, obreros_costo=40))
    s.add(ErpCashPendientesInput(erp_empresa_id=10, file_name='pendientes.csv', row_number=1,
        is_valid=True, import_status='imported'))
    s.commit()
    return s


def test_reabre_solo_mes_borra_reales_y_conserva_manuales_maestros_auditoria_y_posteriores(processed, monkeypatch):
    s = processed
    before = snapshot(s)
    files_before = dict(s.info['inbox'].objects)
    from app.services import erp_sync_inbox
    monkeypatch.setattr(erp_sync_inbox.storage_service, '_get_bucket',
        lambda: pytest.fail('La reapertura no debe acceder a GCP'))
    result = reabrir_periodo(s, '2026-11')
    assert result == {'periodo': '2026-11', 'estado': 'ABIERTO', 'cash_movimientos_eliminados': 6,
        'cash_saldos_eliminados': 6, 'diario_eliminados': 6, 'mayor_eliminados': 12,
        'presupuestos_actualizados': 3, 'marcas_mayor_invalidadas': 3}
    after = snapshot(s)
    for model in (ErpCashDiario, ErpCashSaldo, ErpLibroDiario, ErpLibroMayor):
        assert after[model] == [row for row in before[model]
                               if not (row['periodo_anio'] == 2026 and row['periodo_mes'] == 11)]
    target = next(row for row in after[ErpCashPeriodo] if row['fecha_periodo'] == date(2026, 11, 1))
    assert target['estado'] == 'ABIERTO' and target['cotizacion_dolar'] == 1000
    assert not target['diario_cash_importado'] and not target['mayor_cash_importado']
    assert target['movimientos_count'] == target['saldos_count'] == 0
    assert target['ultima_sincronizacion'] is target['cerrado_en'] is target['cerrado_por_id'] is None
    assert [row for row in after[ErpCashPeriodo] if row['id'] != target['id']] == [
        row for row in before[ErpCashPeriodo] if row['id'] != target['id']]
    account = s.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 600)).one()
    manual = s.exec(select(ErpPresupuesto).where(ErpPresupuesto.erp_cuenta_id == account.id)).one()
    assert (manual.real_ingreso, manual.real_egreso, manual.ingres, manual.egreso,
            manual.obreros_cantidad, manual.obreros_costo) == tuple(map(Decimal, (7, 0, 80, 90, 3, 40)))
    for row in after[ErpPresupuesto]:
        if row['fecha'] != date(2026, 11, 1):
            assert row in before[ErpPresupuesto]
        elif row['erp_cuenta_id'] != account.id:
            assert row['real_ingreso'] == row['real_egreso'] == 0
    for marker in after[ErpActualizacionPeriodo]:
        if marker['fecha_periodo'] == date(2026, 11, 1):
            assert not marker['mayor_vigente']
        else:
            assert marker in before[ErpActualizacionPeriodo]
    for model in MODELS[7:]:
        assert after[model] == before[model]
    assert s.info['inbox'].objects == files_before
    # No tratar la eliminación como una importación vacía ya confirmada.
    from app.services.erp_cash_rebuild_service import rebuild_cash
    with pytest.raises(ValueError, match='Mayor pendiente'):
        rebuild_cash(s, '2026-11', actuals_to='2026-11')
    s.rollback()


def test_fallo_tardio_revierte_borrados_presupuesto_marcas_y_estado(processed, monkeypatch):
    s = processed
    before = snapshot(s)
    execute = s.execute
    def fail(statement, *args, **kwargs):
        if isinstance(statement, Update) and statement.table.name == 'erp_actualizaciones_periodos':
            raise RuntimeError('Fallo al invalidar marcas')
        return execute(statement, *args, **kwargs)
    monkeypatch.setattr(s, 'execute', fail)
    with pytest.raises(RuntimeError, match='invalidar marcas'):
        reabrir_periodo(s, '2026-11')
    assert snapshot(s) == before


def test_reapertura_puede_integrarse_a_transaccion_superior_y_repetirse(processed):
    s = processed
    before = snapshot(s)
    reabrir_periodo(s, '2026-11', auto_commit=False)
    s.rollback()
    assert snapshot(s) == before
    reabrir_periodo(s, '2026-11')
    result = reabrir_periodo(s, '2026-11')
    assert result['estado'] == 'ABIERTO'
    assert all(value == 0 for key, value in result.items() if key not in ('periodo', 'estado'))


def test_periodo_inexistente_o_historico_no_modifica_datos(processed):
    s = processed
    before = snapshot(s)
    for value in ('2026-09', '2025-12', 'invalido'):
        with pytest.raises(ValueError):
            reabrir_periodo(s, value)
        assert snapshot(s) == before


def test_nivel_superior_permite_ultimo_procesado_con_presupuesto_manual_futuro(configured):
    from app.services.erp_sincronizacion_service import reopen_period
    s = configured
    run = start(s, receive(s, december=False))
    assert run.estado == 'COMPLETA', run.error
    account = ErpCuenta(nro_cuenta=600, descripcion='Ingreso manual')
    s.add(account); s.flush()
    project = s.exec(select(Proyecto)).one()
    future = ErpPresupuesto(fecha=date(2026, 12, 1), proyecto_id=project.id,
        erp_cuenta_id=account.id, real_ingreso=7, ingres=80, egreso=90)
    s.add(future); s.commit(); s.refresh(future)
    future_before = future.model_dump()
    result = reopen_period(s, '2026-11', '2026-11')
    assert result['estado'] == 'ABIERTO' and result['diario_eliminados'] == 6
    assert s.get(ErpPresupuesto, future.id).model_dump() == future_before
