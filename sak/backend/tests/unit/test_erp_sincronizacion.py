import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO

import pytest
from sqlmodel import Session, select

from app.models.erp.actualizacion import ErpActualizacion
from app.models.erp.cash_cuenta import ErpCashCuenta
from app.models.erp.cash_diario import ErpCashDiario
from app.models.erp.cash_map import ErpCashMap
from app.models.erp.cash_periodo import ErpCashPeriodo
from app.models.erp.cash_pendientes_input import ErpCashPendientesInput
from app.models.erp.cash_saldo import ErpCashSaldo
from app.models.erp.cuenta import ErpCuenta
from app.models.erp.cuenta_catalogos import ErpRubroContable, ErpSubrubroContable
from app.models.erp.empresa import ErpEmpresa
from app.models.erp.indice import ErpIndice
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.presupuesto import ErpPresupuesto
from app.models.erp.rubro import ErpRubro
from app.models.erp.sincronizacion import ErpSincronizacion, ErpSyncArchivo
from app.models.proyecto import Proyecto
from app.services import erp_sincronizacion_service as service
from app.services import erp_actualizacion_service as books
from app.services.erp_actualizacion_csv import HEADER
from tests.unit.erp_inbox_fake import FakeBucket


def daily_csv(december=True):
    out = StringIO()
    writer = csv.writer(out, delimiter=';')
    writer.writerow([*HEADER, ''])
    for month, amount in [(11, '10'), *([(12, '5')] if december else [])]:
        for account, debit, credit in [(1, amount, '0'), (4100, '0', '-'+amount)]:
            row = [''] * 22
            for i, value in {0:f'01/{month}/2026', 1:'A', 2:str(month), 3:str(account),
                             6:str(account), 7:'Cuenta', 19:debit, 20:credit, 21:'100'}.items():
                row[i] = value
            writer.writerow([*row, ''])
    return out.getvalue().encode()


@pytest.fixture
def configured(db_session, monkeypatch, tmp_path):
    bucket = FakeBucket()
    monkeypatch.setattr(service.inbox.storage_service, '_get_bucket', lambda: bucket)
    db_session.info['inbox'] = bucket
    monkeypatch.setattr(service, 'FILE_ROOT', tmp_path / 'files')
    monkeypatch.setattr(service, 'utcnow', lambda: datetime(2026, 12, 7, tzinfo=timezone.utc))
    # Una apertura externa en este flujo es un error de la prueba, no una dependencia real.
    import psycopg
    monkeypatch.setattr(psycopg, 'connect', lambda *a, **k: pytest.fail('No debe conectarse al ERP'))
    s = db_session
    s.add_all([ErpEmpresa(id=i*10, empresa_id=i, empresa_nombre=f'E{i}') for i in (1, 2, 5)])
    rubro = ErpRubro(nombre='Ingresos')
    contable = ErpRubroContable(nombre='Rubro')
    s.add_all([rubro, contable]); s.flush()
    sub = ErpSubrubroContable(nombre='01 - OBRAS', rubro_contable_id=contable.id)
    s.add(sub); s.flush()
    s.add_all([ErpCuenta(nro_cuenta=1, descripcion='Banco', cod_cuenta='1.01.01.001', tipo='Activo'),
        ErpCuenta(nro_cuenta=4100, descripcion='Ingreso', cod_cuenta='4.01.01.001',
                   rubro_id=rubro.id, rubro_contable_id=contable.id, subrubro_contable_id=sub.id, tipo='Resultado'),
        Proyecto(nombre='Obra', centro_costo=100, responsable_id=1),
        ErpCashPeriodo(fecha_periodo=date(2026, 11, 1), estado='EN_CIERRE'),
        ErpCashPeriodo(fecha_periodo=date(2026, 12, 1), estado='ABIERTO'),
        ErpIndice(codigo='ICC', fecha=date(2026, 10, 1), valor=100)])
    fondo = ErpCashCuenta(descripcion='Banco', tipo='Fondo')
    s.add(fondo); s.flush()
    s.add(ErpCashMap(nro_cta=1, moneda='ARS', map_debe_id=fondo.id, map_haber_id=fondo.id))
    for company in (1, 2, 5):
        for account, amount in [(1, 100), (4100, -100)]:
            s.add(ErpLibroMayor(empresa_id=company, periodo_anio=2026, periodo_mes=10,
                nivel='subcuenta', cuenta_codigo=account, saldo_acumulado=amount))
    s.commit()
    return s


def receive(session, *, december=True):
    return [service.store_files(session, 7, company, f'diario-{company}.csv',
             daily_csv(december and company != 5), False)['id'] for company in (1, 2, 5)]


def pending_csv():
    from app.services.erp_cash_pendientes_import_service import EXPECTED_HEADERS
    out = StringIO()
    writer = csv.writer(out, delimiter=';')
    writer.writerow(EXPECTED_HEADERS)
    writer.writerow(['FC', 'Proveedor', '1', '123', '1', '1', 'Proveedor',
                     '01/12/2026', '01/12/2026', '50', '0', '4100', 'Pendiente'])
    return out.getvalue().encode()


def test_independent_uploads_preserve_other_file_and_do_not_import(configured):
    s = configured
    first = service.store_files(s, 7, 1, pending_name='pendientes.csv', pending=pending_csv(), update_pending=True)
    assert first['nombre_diario'] is None and first['pendientes']
    generation = first['pendientes']['generation']
    second = service.store_files(s, 7, 1, 'diario.csv', daily_csv())
    assert second['pendientes']['generation'] == generation
    daily_generation = second['diario']['generation']
    third = service.store_files(s, 7, 1, pending_name='pendientes.csv', pending=pending_csv(), update_pending=True)
    assert third['diario']['generation'] == daily_generation
    assert third['pendientes']['generation'] != generation
    assert not s.exec(select(ErpCashPendientesInput)).all()
    assert not s.exec(select(ErpSyncArchivo)).all()
    with pytest.raises(ValueError, match='Seleccionar un archivo'):
        service.store_files(s, 7, 1)


@pytest.mark.parametrize('december', [True, False])
def test_pending_only_uses_local_books_without_daily_files_and_retries_cash(configured, monkeypatch, december):
    from app.services import erp_cash_rebuild_service as cash
    s = configured
    ids = receive(s, december=december)
    service.store_files(s, 7, 2, pending_name='pendientes.csv', pending=pending_csv(), update_pending=True)
    initial = start(s, ids, pending_companies=[2])
    assert initial.estado == 'COMPLETA', initial.error
    models = (ErpLibroDiario, ErpLibroMayor, ErpPresupuesto)
    before = {model: [row.model_dump() for row in s.exec(select(model).order_by(model.id))] for model in models}
    periods_before = [(row.id, row.estado, row.cotizacion_dolar, row.diario_cash_importado,
                       row.mayor_cash_importado) for row in s.exec(select(ErpCashPeriodo).order_by(ErpCashPeriodo.id))]
    existing_pending_id = s.exec(select(ErpCashPendientesInput)).one().id
    before_cash = [row.model_dump() for row in s.exec(select(ErpCashDiario).order_by(ErpCashDiario.id))]
    service.store_files(s, 7, 1, pending_name='pendientes.csv', pending=pending_csv(), update_pending=True)
    bucket = s.info['inbox']
    for company in (1, 2, 5):
        del bucket.objects[f'erp/inbox/{company}/diario_operativo.csv']
    bucket.reads.clear()
    def unexpected(*args, **kwargs):
        pytest.fail('Solo pendientes no debe actualizar libros, ICC ni presupuesto')
    monkeypatch.setattr(service.inbox, 'read_daily', unexpected)
    monkeypatch.setattr(service.actualizacion, '_start', unexpected)
    monkeypatch.setattr(service, 'update_budget', unexpected)
    monkeypatch.setattr(service, 'classify_books', unexpected)
    from app.services import erp_libro_mayor_index_service as icc
    monkeypatch.setattr(icc, 'update_libro_mayor_totals_by_icc', unexpected)
    original_reconcile = cash.reconcile_cash
    monkeypatch.setattr(cash, 'reconcile_cash', lambda *args: {'consistente': False})
    result = service.create_sync(s, start='2026-11', file_ids=[1, 2, 5], dollar_rate='',
        close_period=False, user_id=7, pending_companies=[1], tipo='PENDIENTES')
    assert result['tipo'] == 'PENDIENTES'
    assert result['periodo_hasta'] == ('2026-12' if december else '2026-11')
    assert not bucket.reads  # Preflight consulta referencias, no descarga CSV.
    run_id = result['id']
    service.execute_sync(s.get_bind(), run_id, service.claim(s, run_id))
    s.expire_all()
    failed = s.get(ErpSincronizacion, run_id)
    assert failed.estado == 'ERROR' and failed.etapa == 'cash'
    assert [row.model_dump() for row in s.exec(select(ErpCashDiario).order_by(ErpCashDiario.id))] == before_cash
    pending = s.exec(select(ErpCashPendientesInput).where(ErpCashPendientesInput.erp_empresa_id == 10)).one()
    assert pending.erp_empresa_id == 10
    pending_id = pending.id
    # Una entrega de Diario nueva no participa del reintento de solo pendientes.
    service.store_files(s, 7, 1, 'diario.csv', daily_csv())
    monkeypatch.setattr(cash, 'reconcile_cash', original_reconcile)
    service.execute_sync(s.get_bind(), run_id, service.claim(s, run_id))
    s.expire_all()
    run = s.get(ErpSincronizacion, run_id)
    assert run.estado == 'COMPLETA', run.error
    assert set(run.resultado['pasos']) == {'pendientes:1', 'pendientes:2', 'pendientes:5', 'cash'}
    assert run.resultado['pasos']['pendientes:2'] == {'omitido': True}
    assert s.exec(select(ErpCashPendientesInput).where(ErpCashPendientesInput.erp_empresa_id == 10)).one().id == pending_id
    assert s.exec(select(ErpCashPendientesInput).where(ErpCashPendientesInput.erp_empresa_id == 20)).one().id == existing_pending_id
    assert bucket.reads == ['erp/inbox/1/pendientes.csv']
    for model in models:
        assert [row.model_dump() for row in s.exec(select(model).order_by(model.id))] == before[model]
    assert [(row.id, row.estado, row.cotizacion_dolar, row.diario_cash_importado,
             row.mayor_cash_importado) for row in s.exec(select(ErpCashPeriodo).order_by(ErpCashPeriodo.id))] == periods_before
    if december:
        assert any(row.fecha.month == 12 for row in s.exec(select(ErpCashDiario)))


def test_pending_only_requires_selection_valid_local_books_and_no_close(configured):
    s = configured
    args = dict(session=s, start='2026-11', file_ids=[1, 2, 5], dollar_rate='',
                close_period=False, user_id=7, tipo='PENDIENTES')
    with pytest.raises(ValueError, match='al menos una empresa'):
        service.create_sync(**args)
    s.rollback()
    with pytest.raises(ValueError, match='no permite cerrar'):
        service.create_sync(**{**args, 'close_period': True}, pending_companies=[1])
    s.rollback()
    with pytest.raises(ValueError, match='Primero completar'):
        service.create_sync(**args, pending_companies=[1])
    s.rollback()
    initial = start(s, receive(s))
    assert initial.estado == 'COMPLETA'
    marker = books._marker(s, 5, date(2026, 12, 1))
    marker.mayor_vigente = False
    s.add(marker); s.commit()
    with pytest.raises(ValueError, match='2026-12'):
        service.create_sync(**args, pending_companies=[1])
    s.rollback()


def test_failed_full_sync_cannot_be_replaced_with_pending_only(configured):
    s = configured
    result = service.create_sync(s, start='2026-11', file_ids=receive(s), dollar_rate='1000',
        close_period=False, user_id=7)
    run = s.get(ErpSincronizacion, result['id'])
    run.estado = 'ERROR'
    s.add(run); s.commit()
    with pytest.raises(ValueError, match='mismo tipo'):
        service.replace_failed_sync(s, run.id, start='2026-11', file_ids=[1, 2, 5], dollar_rate='',
            close_period=False, user_id=7, pending_companies=[1], tipo='PENDIENTES')
    s.rollback()
    assert s.get(ErpSincronizacion, run.id).estado == 'ERROR'


def start(session, ids, close=False, pending_companies=()):
    result = service.create_sync(session, start='2026-11', file_ids=ids, dollar_rate='1000',
                                 close_period=close, user_id=7, pending_companies=pending_companies)
    token = service.claim(session, result['id'])
    service.execute_sync(session.get_bind(), result['id'], token)
    session.expire_all()
    return session.get(ErpSincronizacion, result['id'])


def test_reopen_superior_blocks_when_any_later_period_has_real_data(configured):
    s = configured
    first = start(s, receive(s), close=True)
    assert first.estado == 'COMPLETA', first.error
    before = {model: [row.model_dump() for row in s.exec(select(model).order_by(model.id))]
              for model in (ErpCashPeriodo, ErpLibroDiario, ErpLibroMayor, ErpCashDiario, ErpCashSaldo, ErpPresupuesto)}
    with pytest.raises(ValueError, match='posteriores'):
        service.reopen_period(s, '2026-11', '2026-12')
    for model in before:
        assert [row.model_dump() for row in s.exec(select(model).order_by(model.id))] == before[model]


def test_reopen_rejects_future_missing_stale_period_and_active_sync(configured):
    s = configured
    october = ErpCashPeriodo(fecha_periodo=date(2026, 10, 1), estado='CERRADO')
    s.add(october); s.commit()
    before = [row.model_dump() for row in s.exec(select(ErpCashPeriodo).order_by(ErpCashPeriodo.id))]
    for selected, current in [('2026-12', '2026-11'),
                              ('2026-09', '2026-11'), ('2026-10', '2026-12'), ('2025-12', '2026-11')]:
        with pytest.raises(ValueError):
            service.reopen_period(s, selected, current)
        assert [row.model_dump() for row in s.exec(select(ErpCashPeriodo).order_by(ErpCashPeriodo.id))] == before
    service.create_sync(s, start='2026-11', file_ids=receive(s), dollar_rate='1000',
                        close_period=False, user_id=7)
    with pytest.raises(ValueError, match='Sincronización ERP'):
        service.reopen_period(s, '2026-10', '2026-11')
    assert [row.estado for row in s.exec(select(ErpCashPeriodo).order_by(ErpCashPeriodo.id))] == [row['estado'] for row in before]


def test_dollar_rate_uses_selected_then_last_previous_and_is_required(configured):
    s = configured
    month = date(2026, 11, 1)
    with pytest.raises(ValueError, match='obligatoria'):
        service.resolve_dollar_rate(s, month, '')
    s.add_all([ErpCashPeriodo(fecha_periodo=date(2026, 9, 1), cotizacion_dolar=900),
               ErpCashPeriodo(fecha_periodo=date(2026, 10, 1), cotizacion_dolar=1000)])
    current = s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == month)).one()
    future = s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == date(2026, 12, 1))).one()
    future.cotizacion_dolar = 1500
    s.add(future); s.commit()
    assert service.resolve_dollar_rate(s, month, '') == 1000
    current.cotizacion_dolar = 1100
    s.add(current); s.commit()
    assert service.resolve_dollar_rate(s, month, '') == 1100
    assert service.resolve_dollar_rate(s, month, '1200') == 1200
    with pytest.raises(ValueError):
        service.resolve_dollar_rate(s, month, '0')


def test_automatic_pending_files_and_dollar_rate_are_applied(configured):
    s = configured
    initial = start(s, receive(s))
    assert initial.estado == 'COMPLETA', initial.error
    service.store_files(s, 7, 1, pending_name='pendientes.csv', pending=pending_csv(), update_pending=True)
    result = service.create_sync(s, start='2026-11', file_ids=[1, 2, 5], dollar_rate='1400',
        close_period=False, user_id=7, pending_companies=None, tipo='PENDIENTES')
    run = s.get(ErpSincronizacion, result['id'])
    assert [key for key, entry in run.configuracion['entregas'].items() if entry['actualizar_pendientes']] == ['1']
    service.execute_sync(s.get_bind(), run.id, service.claim(s, run.id))
    s.expire_all()
    run = s.get(ErpSincronizacion, run.id)
    assert run.estado == 'COMPLETA', run.error
    assert s.exec(select(ErpCashPendientesInput)).one().erp_empresa_id == 10
    current = s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == date(2026, 11, 1))).one()
    assert current.cotizacion_dolar == 1400
    assert current.estado == 'EN_CIERRE'


def test_full_november_december_books_budget_icc_cash_and_only_november_closes(configured):
    s = configured
    excluded = ErpLibroMayor(empresa_id=3,periodo_anio=2024,periodo_mes=1,nivel='subcuenta',
        cuenta_codigo=4100,saldo_acumulado=123,total_debe_actualizado=999)
    s.add_all([excluded, ErpLibroDiario(empresa_id=3,fecha=date(2026,11,1),periodo_anio=2026,
        periodo_mes=11,cuenta_codigo=4100,debe=9990,centro_costo='100',es_obra=True)])
    s.commit(); excluded_id=excluded.id
    run = start(s, receive(s), close=True)
    assert run.estado == 'COMPLETA', run.error
    timings = run.resultado['tiempos']
    assert set(timings) == set(run.resultado['pasos'])
    assert all(len(attempts) == 1 and attempts[0]['estado'] == 'COMPLETA'
               and attempts[0]['duracion_segundos'] >= 0 and attempts[0]['fin']
               for attempts in timings.values())
    assert run.periodo_hasta == date(2026, 12, 1)
    assert s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == date(2026,11,1))).one().estado == 'CERRADO'
    assert s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == date(2026,12,1))).one().estado == 'ABIERTO'
    amounts = {r.fecha.month: r.real_ingreso for r in s.exec(select(ErpPresupuesto))}
    assert amounts == {11: Decimal(30), 12: Decimal(10)}
    rows = s.exec(select(ErpCashDiario)).all()
    assert len(rows) == 10 and all(r.libro_diario_id is not None and r.source_id is None for r in rows)
    saldo = s.exec(select(ErpCashSaldo).where(ErpCashSaldo.empresa_id == 5,
        ErpCashSaldo.periodo_mes == 12)).all()
    assert sum(r.saldo_anterior for r in saldo) == sum(r.saldo_acumulado for r in saldo) == 110
    assert all(r.libro_mayor_id and r.source_id is None for r in saldo)
    assert all(r.total_debe_actualizado is not None for r in s.exec(select(ErpLibroMayor)))
    assert run.resultado['pasos']['cash']['conciliacion']['consistente'] is True
    assert all(run.resultado['pasos'][f'pendientes:{id}']['omitido'] for id in run.configuracion['archivos'])
    assert s.get(ErpLibroMayor,excluded_id).total_debe_actualizado==999
    assert s.exec(select(ErpLibroDiario).where(ErpLibroDiario.empresa_id==3)).one().debe==9990


def test_no_next_month_movements_processes_only_operational_month(configured):
    run = start(configured, receive(configured, december=False))
    assert run.estado == 'COMPLETA', run.error
    assert run.periodo_hasta == run.periodo_desde
    assert 'presupuesto:2026-12' not in run.resultado['pasos']


def test_gcp_preflight_does_not_read_csv_and_execution_reads_once_per_company(configured):
    s = configured
    ids = receive(s)
    bucket = s.info['inbox']
    service.validate_configuration(s, '2026-11', ids, '1000', False, 7)
    assert not bucket.reads
    assert not s.exec(select(ErpSyncArchivo)).all()
    first = start(s, ids)
    assert first.estado == 'COMPLETA', first.error
    assert sorted(bucket.reads) == [f'erp/inbox/{c}/diario_operativo.csv' for c in (1, 2, 5)]
    # Nueva ejecución con la misma entrega: no requiere otra subida.
    second = start(s, ids)
    assert second.estado == 'COMPLETA', second.error
    assert len(bucket.objects) == 3
    assert len(bucket.reads) == 6


def test_gcp_invalid_selected_movement_blocks_all_book_writes(configured):
    s = configured
    ids = receive(s)
    service.store_files(s, 7, 5, 'diario.csv', daily_csv().replace(b';10;', b';incorrecto;'), False)
    run = start(s, ids)
    assert run.estado == 'ERROR' and 'Importe' in run.error
    assert run.etapa == 'lectura'
    assert not s.exec(select(ErpLibroDiario)).all()
    assert not s.exec(select(ErpActualizacion)).all()


def test_gcp_only_includes_next_month_if_it_is_open(configured):
    s = configured
    following = s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == date(2026, 12, 1))).one()
    following.estado = 'CERRADO'
    s.add(following); s.commit()
    run = start(s, receive(s))
    assert run.estado == 'COMPLETA', run.error
    assert run.periodo_hasta == date(2026, 11, 1)
    assert all(row.periodo_mes == 11 for row in s.exec(select(ErpLibroDiario)))


def test_gcp_upload_is_blocked_while_reserved_and_changed_files_block_retry(configured, monkeypatch):
    s = configured
    ids = receive(s)
    result = service.create_sync(s, start='2026-11', file_ids=ids, dollar_rate='1000', close_period=False, user_id=7)
    with pytest.raises(ValueError, match='curso'):
        service.store_files(s, 7, 1, 'nuevo.csv', daily_csv(), False)
    s.rollback()
    # Simula un fallo recuperable, sin mantener una ejecución activa.
    run = s.get(ErpSincronizacion, result['id'])
    run.estado = 'ERROR'
    s.add(run); s.commit()
    service.store_files(s, 7, 1, 'nuevo.csv', daily_csv(False), False)
    with pytest.raises(ValueError, match='cambiaron'):
        service.claim(s, run.id)
    s.rollback()
    assert s.get(ErpSincronizacion, run.id).estado == 'ERROR'


def test_icc_requirements_are_checked_in_its_stage_after_books(configured):
    s = configured
    for index in s.exec(select(ErpIndice)):
        s.delete(index)
    s.commit()
    run = start(s, receive(s))
    assert run.estado == 'ERROR' and run.etapa == 'icc'
    assert all(f'libros:{c}' in run.resultado['pasos'] for c in (1, 2, 5))
    assert not s.exec(select(ErpCashDiario)).all()


def test_legacy_execution_can_still_be_resumed_from_database_files(configured):
    s = configured
    files = [ErpSyncArchivo(empresa_id=c, usuario_id=7, nombre_diario='original.csv',
                           diario=daily_csv(), actualizar_pendientes=False) for c in (1, 2, 5)]
    s.add_all(files); s.commit()
    run = ErpSincronizacion(usuario_id=7, periodo_desde=date(2026,11,1), periodo_hasta=date(2026,12,1),
        configuracion={'archivos':[f.id for f in files], 'cotizacion_dolar':'1000', 'cerrar_periodo':False},
        resultado={'pasos':{}, 'hijas':{}})
    s.add(run); s.commit()
    service.execute_sync(s.get_bind(), run.id, service.claim(s, run.id))
    s.expire_all()
    assert s.get(ErpSincronizacion, run.id).estado == 'COMPLETA'


def test_month_rollback_and_resume_preserve_confirmed_diary_ids(configured, monkeypatch):
    s = configured
    original = books.recalcular_mayor_mes
    def fail(session, company, month):
        result = original(session, company, month)
        if company == 1 and month.month == 12:
            raise RuntimeError('Fallo diciembre')
        return result
    monkeypatch.setattr(books, 'recalcular_mayor_mes', fail)
    run = start(s, receive(s))
    assert run.estado == 'ERROR' and 'Fallo diciembre' in run.error
    rows = s.exec(select(ErpLibroDiario)).all()
    assert len(rows) == 2 and all(r.empresa_id == 1 and r.periodo_mes == 11 for r in rows)
    ids = {r.id for r in rows}
    assert not s.exec(select(ErpCashDiario)).all()
    assert not s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo == date(2026,11,1))).one().diario_cash_importado
    monkeypatch.setattr(books, 'recalcular_mayor_mes', original)
    child=s.get(ErpActualizacion,run.resultado['hijas']['1'])
    child.archivo_conservado=str(service.FILE_ROOT/'otra-instancia'/'inexistente.csv')
    s.add(child); s.commit()
    token = service.claim(s, run.id)
    service.execute_sync(s.get_bind(), run.id, token)
    s.expire_all()
    assert s.get(ErpSincronizacion, run.id).estado == 'COMPLETA'
    assert {r.id for r in s.exec(select(ErpLibroDiario).where(ErpLibroDiario.empresa_id == 1,
        ErpLibroDiario.periodo_mes == 11))} == ids


def test_upload_only_and_required_companies_and_pending_on_validation(configured):
    s = configured
    ids = receive(s)
    assert not s.exec(select(ErpLibroDiario)).all()
    with pytest.raises(ValueError, match='pendientes CSV'):
        service.store_files(s, 7, 1, 'diario.csv', daily_csv(), True)
    with pytest.raises(ValueError, match='exactamente'):
        service.create_sync(s, start='2026-11', file_ids=ids[:2], dollar_rate='1000', close_period=False, user_id=7)
    assert not s.exec(select(ErpSincronizacion)).all()


def test_active_execution_excludes_independent_cash_and_updates(configured):
    from app.services.erp_cash_rebuild_service import rebuild_cash
    s = configured
    result = service.create_sync(s, start='2026-11', file_ids=receive(s), dollar_rate='1000', close_period=False, user_id=7)
    token = service.claim(s, result['id'])
    with pytest.raises(ValueError, match='Sincronización ERP'):
        rebuild_cash(s, '2026-11')
    s.rollback()
    with pytest.raises(ValueError, match='todavía'):
        service.claim(s, result['id'])
    s.rollback()
    row = s.get(ErpSincronizacion, result['id'])
    row.lease_hasta = service.utcnow() - timedelta(seconds=1)
    s.add(row); s.commit()
    assert service.sync_info(row)['reintentable']
    replacement = service.claim(s, row.id)
    assert replacement != token
    with pytest.raises(ValueError, match='otro trabajador'):
        service._owned(s, row.id, token)


def test_cash_failure_rolls_back_close_and_retries_only_cash(configured, monkeypatch):
    from app.services import erp_cash_rebuild_service as cash
    s = configured
    original = cash.reconcile_cash
    reconciliation = {'consistente': False, 'controles': 20, 'diferencias': 1, 'detalle': [
        {'control': 'continuidad_saldos', 'empresa_id': 1, 'periodo': '2026-11',
         'cuenta_codigo': 1, 'actual': '0', 'esperado': '100', 'diferencia': '-100'}]}
    monkeypatch.setattr(cash, 'reconcile_cash', lambda *args: reconciliation)
    run = start(s, receive(s), close=True)
    assert run.estado == 'ERROR' and 'conciliación' in run.error
    assert run.resultado['tiempos']['cash'][0]['estado'] == 'ERROR'
    failed_log = run.resultado['validaciones'][-1]
    assert failed_log['etapa'] == 'cash' and failed_log['estado'] == 'ERROR'
    assert failed_log['detalle']['diferencias'] == reconciliation['diferencias']
    assert failed_log['detalle']['detalle'][0] == {**reconciliation['detalle'][0], 'cuenta_descripcion': 'Banco'}
    assert '1 diferencia' in run.error
    initial_timings = run.resultado['tiempos']['libros:1']
    assert not s.exec(select(ErpCashDiario)).all()
    assert s.exec(select(ErpCashPeriodo).where(ErpCashPeriodo.fecha_periodo==date(2026,11,1))).one().estado=='EN_CIERRE'
    ids={r.id for r in s.exec(select(ErpLibroDiario))}
    monkeypatch.setattr(cash,'reconcile_cash',original)
    service.execute_sync(s.get_bind(),run.id,service.claim(s,run.id))
    s.expire_all()
    assert s.get(ErpSincronizacion,run.id).estado=='COMPLETA'
    timings = s.get(ErpSincronizacion,run.id).resultado['tiempos']
    assert timings['libros:1'] == initial_timings
    assert [attempt['estado'] for attempt in timings['cash']] == ['ERROR', 'COMPLETA']
    logs = s.get(ErpSincronizacion, run.id).resultado['validaciones']
    assert failed_log in logs
    assert logs[-1]['etapa'] == 'cash' and logs[-1]['estado'] == 'CORRECTO'
    assert {r.id for r in s.exec(select(ErpLibroDiario))}==ids


def test_completed_child_keeps_new_accounts_when_parent_resumes(configured):
    s = configured
    ids = [service.store_files(s, 7, company, f'diario-{company}.csv',
        daily_csv().replace(b';4100;', b';999;') if company == 1 else daily_csv(), False)['id']
        for company in (1, 2, 5)]
    run = start(s, ids)
    assert run.estado == 'COMPLETA', run.error
    assert run.resultado['pasos']['libros:1']['meses'][0]['cuentas_nuevas'] == [999]
    # Interrupcion luego de confirmar el hijo y antes de registrar el paso del padre.
    steps = dict(run.resultado['pasos'])
    del steps['libros:1']
    run.resultado = {**run.resultado, 'pasos': steps}
    run.estado = 'ERROR'
    s.add(run); s.commit()
    service.execute_sync(s.get_bind(), run.id, service.claim(s, run.id))
    s.expire_all()
    resumed = s.get(ErpSincronizacion, run.id)
    assert resumed.estado == 'COMPLETA', resumed.error
    months = resumed.resultado['pasos']['libros:1']['meses']
    assert months[0]['cuentas_nuevas'] == [999]
    assert all('lineas' not in month for month in months)


def test_pending_on_imports_once_and_business_id_is_translated(configured):
    from app.services.erp_cash_pendientes_import_service import EXPECTED_HEADERS
    s=configured
    out=StringIO(); writer=csv.writer(out,delimiter=';'); writer.writerow(EXPECTED_HEADERS)
    writer.writerow(['FC','Proveedor','1','123','1','1','Proveedor','01/12/2026','01/12/2026','50','0','4100','Pendiente'])
    first=service.store_files(s,7,1,'diario.csv',daily_csv(),True,'pendientes.csv',out.getvalue().encode())['id']
    others=[service.store_files(s,7,c,'diario.csv',daily_csv(),False)['id'] for c in (2,5)]
    run=start(s,[first,*others],pending_companies=[1])
    assert run.estado=='COMPLETA',run.error
    pending=s.exec(select(ErpCashPendientesInput)).all()
    assert len(pending)==1 and pending[0].erp_empresa_id==10
    assert run.resultado['pasos'][f'pendientes:{first}']['rows_imported']==1


def test_corrected_files_replace_failed_execution_atomically(configured,monkeypatch):
    from app.services import erp_cash_rebuild_service as cash
    s=configured
    original=cash.reconcile_cash
    monkeypatch.setattr(cash,'reconcile_cash',lambda *args:{'consistente':False})
    previous=start(s,receive(s))
    assert previous.estado=='ERROR'
    with pytest.raises(ValueError):
        service.replace_failed_sync(s,previous.id,start='2026-11',file_ids=[],dollar_rate='1000',close_period=False,user_id=7)
    s.rollback(); s.expire_all()
    assert s.get(ErpSincronizacion,previous.id).estado=='ERROR'
    monkeypatch.setattr(cash,'reconcile_cash',original)
    result=service.replace_failed_sync(s,previous.id,start='2026-11',file_ids=receive(s),dollar_rate='1000',close_period=False,user_id=7)
    assert result['id']!=previous.id
    service.execute_sync(s.get_bind(),result['id'],service.claim(s,result['id']))
    s.expire_all()
    assert s.get(ErpSincronizacion,result['id']).estado=='COMPLETA'
    assert s.get(ErpSincronizacion,previous.id).estado=='REEMPLAZADA'


def test_http_upload_stores_original_compressed_csv_and_reports_job_without_binary(configured,monkeypatch):
    import gzip
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from app.api.auth import get_current_user
    from app.db import get_session
    from app.routers import erp_sincronizacion_router as router
    app=FastAPI(); app.include_router(router.erp_sincronizacion_router)
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=7)
    app.dependency_overrides[get_session]=lambda:configured
    scheduled=[]
    monkeypatch.setattr(router,'execute_sync',lambda *args:scheduled.append(args[1]))
    ids=[]
    with TestClient(app) as client:
        for company in (1,2,5):
            response=client.post('/erp/sincronizaciones/archivos',data={'empresa_id':company,
                'actualizar_pendientes':'false','diario_comprimido':'true'},
                files={'diario':('diario.csv',gzip.compress(daily_csv()),'application/gzip')})
            assert response.status_code==200,response.text
            ids.append(response.json()['id'])
            assert configured.info['inbox'].objects[f'erp/inbox/{company}/diario_operativo.csv']['content']==daily_csv()
            assert not configured.exec(select(ErpSyncArchivo)).all()
        payload={'periodo':'2026-11','archivos':ids,'cotizacion_dolar':'1000'}
        assert client.post('/erp/sincronizaciones/alcance',json=payload).json()['periodo_hasta']=='2026-11'
        assert not configured.info['inbox'].reads
        assert len(client.get('/erp/sincronizaciones/archivos').json()) == 3
        response=client.post('/erp/sincronizaciones',json=payload)
        assert response.status_code==202,response.text
        assert scheduled==[response.json()['id']]
        assert client.get('/erp/sincronizaciones/ultima').json()['estado']=='EJECUTANDO'
        assert 'worker_token' not in response.json()
        assert response.json()['servidor_ahora'].endswith('+00:00')
        history = client.get('/erp/sincronizaciones/historial')
        assert history.status_code == 200
        assert history.json()[0]['id'] == response.json()['id']
        assert 'resultado' not in history.json()[0]
        detail = client.get(f"/erp/sincronizaciones/{response.json()['id']}").json()
        assert detail['resultado']['validaciones'][0]['etapa'] == 'validar'
        assert client.get('/erp/sincronizaciones/historial?limit=0').status_code == 422


def test_http_pending_upload_and_pending_only_execution_do_not_require_daily_or_rate(configured, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from app.api.auth import get_current_user
    from app.db import get_session
    from app.routers import erp_sincronizacion_router as router
    s = configured
    initial = start(s, receive(s))
    assert initial.estado == 'COMPLETA'
    for company in (1, 2, 5):
        del s.info['inbox'].objects[f'erp/inbox/{company}/diario_operativo.csv']
    app = FastAPI()
    app.include_router(router.erp_sincronizacion_router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=7)
    app.dependency_overrides[get_session] = lambda: s
    scheduled = []
    monkeypatch.setattr(router, 'execute_sync', lambda *args: scheduled.append(args[1]))
    with TestClient(app) as client:
        response = client.post('/erp/sincronizaciones/archivos', data={'empresa_id': 2},
            files={'pendientes': ('pendientes.csv', pending_csv(), 'text/csv')})
        assert response.status_code == 200, response.text
        assert response.json()['nombre_diario'] is None
        assert response.json()['pendientes']
        payload = {'periodo': '2026-11', 'archivos': [1, 2, 5], 'tipo': 'PENDIENTES',
                   'actualizar_pendientes': [2]}
        scope = client.post('/erp/sincronizaciones/alcance', json=payload)
        assert scope.status_code == 200, scope.text
        assert scope.json() == {'periodo_desde': '2026-11', 'periodo_hasta': '2026-12',
                               'incluye_siguiente_si_movimientos': False}
        response = client.post('/erp/sincronizaciones', json=payload)
        assert response.status_code == 202, response.text
        assert response.json()['tipo'] == 'PENDIENTES'
        assert scheduled == [response.json()['id']]


def test_cash_panel_warns_while_sync_is_pending(configured):
    from app.models.erp.cash_diario_panel import get_cash_panel
    s=configured
    result=service.create_sync(s,start='2026-11',file_ids=receive(s),dollar_rate='1000',close_period=False,user_id=7)
    panel=get_cash_panel(s,'2026-11')
    assert panel['sincronizacion_pendiente']=={'id':result['id'],'estado':'PENDIENTE','desde':'2026-11','hasta':'2026-11'}


@pytest.mark.parametrize('code,subrubro,center,is_work', [
    ('1.05.01.001', None, '100', True),
    ('4.01.01.001', None, '100', True),
    ('5.01.01.001', None, '999', False),
    ('5.01.01.001', None, None, False),
    ('5.01.01.001', 'Otros', '100', True),
    (None, 'Otros', '100', True),
    (None, '01 - OBRAS', '100', True),
    (None, None, '100', True),
    ('4.01.01.001', '01 - OBRAS', '100', True),
    ('5.01.01.001', '01 - OBRAS', '100', True),
])
def test_work_uses_project_center_independently_of_account_classification(
        configured, code, subrubro, center, is_work):
    from app.services.erp_sync_local_consumers import classify_books
    s = configured
    category = None
    if subrubro:
        category = ErpSubrubroContable(nombre=subrubro, rubro_contable_id=1)
        if subrubro == '01 - OBRAS':
            category = s.exec(select(ErpSubrubroContable)).one()
        else:
            s.add(category); s.flush()
    account = ErpCuenta(nro_cuenta=999, descripcion='Prueba', cod_cuenta=code,
        origen_alta='CSV', estado_clasificacion='PENDIENTE',
        rubro_contable_id=category.rubro_contable_id if category else None,
        subrubro_contable_id=category.id if category else None)
    diary = ErpLibroDiario(empresa_id=1, fecha=date(2026, 11, 1), periodo_anio=2026,
        periodo_mes=11, cuenta_codigo=999, centro_costo=center, debe=10, es_obra=not is_work)
    ledger = ErpLibroMayor(empresa_id=1, periodo_anio=2026, periodo_mes=11, nivel='subcuenta',
        cuenta_codigo=999, centro_costo=center, saldo_acumulado=10, es_obra=not is_work)
    s.add_all([account, diary, ledger]); s.commit()
    result = classify_books(s, date(2026, 11, 1), date(2026, 11, 1))
    assert result == {'filas': 2}
    s.refresh(diary); s.refresh(ledger); s.refresh(account)
    assert diary.es_obra is is_work and ledger.es_obra is is_work
    assert account.estado_clasificacion == 'PENDIENTE'


@pytest.mark.parametrize('center,is_work', [(' \t100\n', True), ('\u00a0100\u3000', True),
                                         ('0100', False), ('0', False), (' \t', False)])
def test_work_bulk_updates_preserve_normalization_and_skip_unchanged_rows(configured, center, is_work):
    from app.services.erp_sync_local_consumers import classify_books
    s = configured
    row = ErpLibroDiario(empresa_id=1, fecha=date(2026,11,1), periodo_anio=2026,
                         periodo_mes=11, cuenta_codigo=1, centro_costo=center, es_obra=not is_work)
    excluded = ErpLibroDiario(empresa_id=3, fecha=row.fecha, periodo_anio=2026,
                              periodo_mes=11, cuenta_codigo=1, centro_costo=center, es_obra=not is_work)
    s.add_all([row, excluded]); s.commit()
    classify_books(s, date(2026,11,1), date(2026,11,1))
    s.refresh(row); s.refresh(excluded)
    assert row.es_obra is is_work and excluded.es_obra is not is_work
    saved = row.version, row.updated_at
    classify_books(s, date(2026,11,1), date(2026,11,1))
    s.refresh(row)
    assert (row.version, row.updated_at) == saved


@pytest.mark.xfail(strict=True, reason='AUD-07: las altas de un mes confirmado no llegan al padre si falla el siguiente')
def test_audit_partial_month_new_accounts_reach_sync_response(configured, monkeypatch):
    s = configured
    original = books.recalcular_mayor_mes
    def fail(session, company, month):
        if company == 1 and month.month == 12:
            raise RuntimeError('Interrupcion diciembre')
        return original(session, company, month)
    monkeypatch.setattr(books, 'recalcular_mayor_mes', fail)
    ids = [service.store_files(s, 7, company, f'diario-{company}.csv',
        daily_csv().replace(b';4100;', b';999;') if company == 1 else daily_csv(), False)['id']
        for company in (1, 2, 5)]
    run = start(s, ids)
    assert run.estado == 'ERROR'
    account = s.exec(select(ErpCuenta).where(ErpCuenta.nro_cuenta == 999)).one()
    assert account.estado_clasificacion == 'PENDIENTE'
    child = s.get(ErpActualizacion, run.resultado['hijas']['1'])
    assert child.resultado['meses'][0]['cuentas_nuevas'] == [999]
    response = service.sync_info(run)
    visible = {number for key, value in response['resultado']['pasos'].items()
        if key.startswith('libros:') for month in value.get('meses', [])
        for number in month.get('cuentas_nuevas', [])}
    assert 999 in visible
