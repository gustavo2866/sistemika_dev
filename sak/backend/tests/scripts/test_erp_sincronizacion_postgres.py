"""Contratos PostgreSQL en un esquema aislado, sin ejecutar datos de negocio."""
import os
import uuid
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool
from sqlmodel import Session, create_engine, select

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.actualizacion import ErpActualizacion
from app.models.erp.empresa import ErpEmpresa
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.models.erp.cash_diario import ErpCashDiario
from app.models.erp.sincronizacion import ErpSincronizacion
from app.services.erp_actualizacion_csv import HEADER, leer_csv
from app.services import erp_actualizacion_service as books
from app.services.erp_sincronizacion_service import claim, _owned
from app.services.erp_sync_guard import protect_sync, sync_worker


@pytest.fixture
def pg_sync():
    value = os.getenv('ERP_ACTUALIZACION_TEST_DB_URL')
    if not value:
        pytest.skip('Requiere PostgreSQL explicito para esquema aislado')
    url = make_url(value)
    url = url.set(host=url.host.replace('-pooler.', '.'))
    admin = create_engine(url, poolclass=NullPool)
    schema = 'test_erp_sync_' + uuid.uuid4().hex
    tables = ('erp_cuentas', 'erp_empresas', 'erp_libro_diario', 'erp_libro_mayor',
        'erp_actualizaciones', 'erp_actualizaciones_periodos', 'erp_sincronizaciones',
        'erp_sync_archivos', 'erp_cash_diarios', 'erp_cash_saldos',
        'erp_cash_periodos', 'erp_presupuestos', 'erp_rubros')
    with admin.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{schema}"'))
        for table in tables:
            c.execute(text(f'CREATE TABLE "{schema}"."{table}" (LIKE public."{table}" INCLUDING ALL)'))
            c.execute(text(f'CREATE SEQUENCE "{schema}"."{table}_test_seq"'))
            c.execute(text(f'ALTER TABLE "{schema}"."{table}" ALTER COLUMN id '
                           f"SET DEFAULT nextval('{schema}.{table}_test_seq')"))
        c.execute(text(f'ALTER TABLE "{schema}".erp_cash_diarios ADD CONSTRAINT test_local_diario '
                       f'FOREIGN KEY(libro_diario_id) REFERENCES "{schema}".erp_libro_diario(id) ON DELETE SET NULL'))
        c.execute(text(f'ALTER TABLE "{schema}".erp_cash_saldos ADD CONSTRAINT test_local_mayor '
                       f'FOREIGN KEY(libro_mayor_id) REFERENCES "{schema}".erp_libro_mayor(id) ON DELETE SET NULL'))
    target = create_engine(url, poolclass=NullPool, connect_args={'options':f'-csearch_path={schema}'})
    try:
        with Session(target) as s:
            s.add_all([ErpEmpresa(empresa_id=1, empresa_nombre='Prueba'),
                ErpCuenta(nro_cuenta=100, descripcion='Cuenta', cod_cuenta='1.01.01.001'),
                ErpLibroMayor(empresa_id=1, periodo_anio=2025, periodo_mes=12, nivel='subcuenta',
                              cuenta_codigo=100, saldo_acumulado=100)])
            s.commit()
        yield target
    finally:
        target.dispose()
        assert schema.startswith('test_erp_sync_') and len(schema) == 46
        with admin.begin() as c:
            c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def test_pg_owner_fencing_nullable_source_and_fk_set_null(pg_sync):
    with Session(pg_sync) as s:
        run = ErpSincronizacion(usuario_id=7, periodo_desde=date(2026,1,1), periodo_hasta=date(2026,1,1))
        s.add(run); s.commit(); run_id = run.id
        token = claim(s, run_id)
    with Session(pg_sync) as s:
        with pytest.raises(ValueError, match='Sincronización ERP'):
            protect_sync(s, lock=True)
    context = sync_worker.set((run_id, token))
    try:
        with Session(pg_sync) as s:
            protect_sync(s, lock=True)
            rows = [ErpLibroDiario(empresa_id=1,fecha=date(2026,1,1),periodo_anio=2026,
                periodo_mes=1,cuenta_codigo=100,debe=10) for _ in range(2)]
            s.add_all(rows); s.flush()
            s.add_all([ErpCashDiario(empresa_id=1,fecha=r.fecha,periodo_anio=2026,periodo_mes=1,
                cuenta_codigo=100,debe=10,libro_diario_id=r.id) for r in rows])
            s.commit()
            assert len(s.exec(select(ErpCashDiario)).all()) == 2
            first_id = rows[0].id
            s.add(ErpCashDiario(empresa_id=1,fecha=date(2026,1,1),periodo_anio=2026,periodo_mes=1,
                              cuenta_codigo=100,libro_diario_id=first_id))
            with pytest.raises(IntegrityError):
                s.commit()
            s.rollback()
            s.delete(s.get(ErpLibroDiario, first_id)); s.commit()
            cash = s.exec(select(ErpCashDiario)).all()
            assert len(cash) == 2 and sum(r.libro_diario_id is None for r in cash) == 1
    finally:
        sync_worker.reset(context)


def test_pg_reapertura_con_triggers_y_fk_revierte_fallo_tardio(pg_sync, monkeypatch):
    from sqlalchemy.sql.dml import Update
    from app.models.erp.actualizacion import ErpActualizacionPeriodo
    from app.models.erp.cash_periodo import ErpCashPeriodo
    from app.models.erp.cash_saldo import ErpCashSaldo
    from app.models.erp.presupuesto import ErpPresupuesto
    from app.models.erp.rubro import ErpRubro
    from app.services.erp_periodo_reapertura_service import reabrir_periodo

    with pg_sync.begin() as c:
        for table, args in {
            'erp_libro_diario': "'periodo_anio', 'periodo_mes'",
            'erp_libro_mayor': "'periodo_anio', 'periodo_mes'",
            'erp_cash_diarios': "'periodo_anio', 'periodo_mes'",
            'erp_cash_saldos': "'periodo_anio', 'periodo_mes'",
            'erp_presupuestos': "'fecha'", 'erp_cash_periodos': "'fecha_periodo'",
        }.items():
            c.execute(text(f'CREATE TRIGGER protect_closed_actuals BEFORE DELETE OR UPDATE ON {table} '
                           f'FOR EACH ROW EXECUTE FUNCTION public.protect_closed_erp_actuals({args})'))
    with Session(pg_sync) as s:
        rubro = ErpRubro(nombre='Ingresos')
        s.add(rubro); s.flush()
        account = s.exec(select(ErpCuenta)).one()
        account.rubro_id = rubro.id
        p = ErpCashPeriodo(fecha_periodo=date(2026, 1, 1), estado='CERRADO',
            cotizacion_dolar=1000, diario_cash_importado=True, mayor_cash_importado=True,
            movimientos_count=1, saldos_count=1)
        diary = ErpLibroDiario(empresa_id=1, fecha=p.fecha_periodo, periodo_anio=2026,
            periodo_mes=1, cuenta_codigo=100, debe=10)
        major = ErpLibroMayor(empresa_id=1, periodo_anio=2026, periodo_mes=1,
            nivel='subcuenta', cuenta_codigo=100, saldo_acumulado=110)
        run = ErpActualizacion(empresa_id=1, periodo_desde=p.fecha_periodo,
            periodo_hasta=p.fecha_periodo, tipo='CSV', estado='COMPLETA')
        s.add_all([account, p, diary, major, run]); s.flush()
        marker = ErpActualizacionPeriodo(empresa_id=1, fecha_periodo=p.fecha_periodo,
            mayor_vigente=True, ejecucion_id=run.id)
        budget = ErpPresupuesto(fecha=p.fecha_periodo, proyecto_id=1, erp_cuenta_id=account.id,
            real_ingreso=10, real_egreso=5, ingres=50, egreso=60)
        s.add_all([marker, budget,
            ErpCashDiario(empresa_id=1, fecha=p.fecha_periodo, periodo_anio=2026,
                periodo_mes=1, cuenta_codigo=100, libro_diario_id=diary.id),
            ErpCashSaldo(empresa_id=1, periodo_anio=2026, periodo_mes=1,
                nivel='subcuenta', cuenta_codigo=100, libro_mayor_id=major.id)])
        s.commit()
        period_id, diary_id, run_id, marker_id, budget_id = p.id, diary.id, run.id, marker.id, budget.id
        execute = s.execute
        def fail(statement, *args, **kwargs):
            if isinstance(statement, Update) and statement.table.name == 'erp_actualizaciones_periodos':
                raise RuntimeError('Fallo tardio de prueba')
            return execute(statement, *args, **kwargs)
        monkeypatch.setattr(s, 'execute', fail)
        with pytest.raises(RuntimeError, match='Fallo tardio'):
            reabrir_periodo(s, '2026-01')
        assert s.get(ErpCashPeriodo, period_id).estado == 'CERRADO'
        assert s.get(ErpLibroDiario, diary_id) is not None
        assert s.get(ErpActualizacionPeriodo, marker_id).mayor_vigente
        assert s.get(ErpPresupuesto, budget_id).real_ingreso == 10
        assert len(s.exec(select(ErpCashSaldo)).all()) == 1
        monkeypatch.setattr(s, 'execute', execute)
        result = reabrir_periodo(s, '2026-01')
        assert all(result[key] == 1 for key in result if key not in ('periodo', 'estado'))
        assert s.get(ErpCashPeriodo, period_id).estado == 'ABIERTO'
        assert s.get(ErpCashPeriodo, period_id).cotizacion_dolar == 1000
        assert not s.exec(select(ErpLibroDiario)).all()
        assert not s.exec(select(ErpCashDiario)).all()
        assert not s.exec(select(ErpCashSaldo)).all()
        assert s.exec(select(ErpLibroMayor)).one().periodo_anio == 2025
        assert not s.get(ErpActualizacionPeriodo, marker_id).mayor_vigente
        assert s.get(ErpActualizacion, run_id).estado == 'COMPLETA'
        budget = s.get(ErpPresupuesto, budget_id)
        assert (budget.real_ingreso, budget.real_egreso, budget.ingres, budget.egreso) == (0, 0, 50, 60)


def test_pg_bounded_child_month_rollback_resume_without_touching_later_major(pg_sync,tmp_path,monkeypatch):
    import csv
    from app.services.erp_sincronizacion_service import claim
    with Session(pg_sync) as s:
        run = ErpSincronizacion(usuario_id=7, periodo_desde=date(2026,1,1), periodo_hasta=date(2026,2,1))
        s.add_all([run, ErpLibroMayor(empresa_id=1, periodo_anio=2026,periodo_mes=3,
                                    nivel='subcuenta',cuenta_codigo=100,saldo_acumulado=999)])
        s.commit(); token = claim(s,run.id); parent_id=run.id
    path=tmp_path/'diario.csv'
    with path.open('w',encoding='utf-8',newline='') as output:
        writer=csv.writer(output,delimiter=';'); writer.writerow([*HEADER,''])
        for month in (1,2):
            row=['']*22
            for index,value in {0:f'01/{month:02d}/2026',6:'100',19:'10',20:'0'}.items():row[index]=value
            writer.writerow([*row,''])
    csv_data=leer_csv(path,date(2026,1,1),date(2026,2,1),archive_dir=tmp_path/'archive')
    context=sync_worker.set((parent_id,token))
    original=books.recalcular_mayor_mes
    def fail(session,company,month):
        result=original(session,company,month)
        if month.month==2:raise RuntimeError('Fallo despues del flush')
        return result
    try:
        child_id=books._start(pg_sync,1,date(2026,1,1),date(2026,2,1),csv_data,limitado=True)
        monkeypatch.setattr(books,'recalcular_mayor_mes',fail)
        with pytest.raises(books.ActualizacionError):
            books._execute(pg_sync,1,date(2026,1,1),date(2026,2,1),csv_data,run_id=child_id)
        with Session(pg_sync) as s:
            january=s.exec(select(ErpLibroDiario)).one()
            assert january.periodo_mes==1
            confirmed_id=january.id
        monkeypatch.setattr(books,'recalcular_mayor_mes',original)
        with Session(pg_sync) as s:
            child = s.get(ErpActualizacion, child_id)
            child.archivo_conservado = str(tmp_path/'copia-temporal-ya-eliminada.csv')
            s.add(child); s.commit()
        assert books.reanudar_actualizacion(pg_sync,child_id,csv_recibido=csv_data)['estado']=='COMPLETA'
        with Session(pg_sync) as s:
            assert s.get(ErpLibroDiario,confirmed_id) is not None
            assert s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_mes==3)).one().saldo_acumulado==999
    finally:
        sync_worker.reset(context)
