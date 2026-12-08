"""Compara funciones anteriores y actuales en dos esquemas aislados de DEV."""
import importlib.util
import json
import os
import uuid
from datetime import date
from decimal import localcontext
from pathlib import Path
from time import perf_counter

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlmodel import Session, create_engine

from app.db import ENV
from app.services import erp_actualizacion_service as current
from app.services import erp_sync_local_consumers as work


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snapshot(engine):
    with engine.connect() as c:
        return c.execute(text('''SELECT empresa_id,periodo_anio,periodo_mes,nivel,cuenta_codigo,
            tipo_subcuenta,nro_subcuenta,centro_costo,total_debe,total_haber,saldo_anterior,
            saldo_periodo,saldo_acumulado,total_debe_actualizado,total_haber_actualizado,es_obra
            FROM erp_libro_mayor ORDER BY periodo_anio,periodo_mes,cuenta_codigo,
            tipo_subcuenta NULLS FIRST,nro_subcuenta NULLS FIRST,centro_costo NULLS FIRST''')).all()


def main():
    assert ENV == 'dev'
    url = make_url(os.environ['ERP_ACTUALIZACION_TEST_DB_URL'])
    url = url.set(host=url.host.replace('-pooler.', '.'))
    admin = create_engine(url, poolclass=NullPool)
    tag = uuid.uuid4().hex
    schemas = [f'test_erp_perf_{tag}_{name}' for name in ('old', 'new')]
    engines = []
    tables = ('erp_libro_diario', 'erp_libro_mayor', 'erp_actualizaciones_periodos', 'proyectos')
    try:
        with admin.connect().execution_options(isolation_level='REPEATABLE READ') as c, c.begin():
            c.execute(text("SET LOCAL statement_timeout = '90s'"))
            for schema in schemas:
                c.execute(text(f'CREATE SCHEMA "{schema}"'))
                for table in tables:
                    c.execute(text(f'CREATE TABLE "{schema}".{table} (LIKE public.{table} INCLUDING ALL)'))
                    c.execute(text(f'CREATE SEQUENCE "{schema}".{table}_seq'))
                    c.execute(text(f'ALTER TABLE "{schema}".{table} ALTER COLUMN id '
                                   f"SET DEFAULT nextval('{schema}.{table}_seq')"))
                    if table in ('erp_libro_diario', 'erp_libro_mayor'):
                        c.execute(text(f'INSERT INTO "{schema}".{table} SELECT * FROM public.{table} '
                            'WHERE empresa_id=1 AND ((periodo_anio=2025 AND periodo_mes=12) '
                            'OR (periodo_anio=2026 AND periodo_mes IN (1,2)))'))
                    elif table == 'proyectos':
                        c.execute(text(f'INSERT INTO "{schema}".{table} SELECT * FROM public.{table}'))
                    c.execute(text(f"SELECT setval('{schema}.{table}_seq', "
                        f'COALESCE((SELECT max(id) FROM "{schema}".{table}),0)+1,false)'))
                engines.append(create_engine(url, poolclass=NullPool,
                    connect_args={'options': f'-csearch_path={schema}'}))
        before = load('erp_perf_before_erp_actualizacion_service')
        before_work = load('erp_perf_before_erp_sync_local_consumers')
        results = {}
        for name, engine, calculate, classify in zip(('antes', 'despues'), engines,
                (before.recalcular_mayor_mes, current.recalcular_mayor_mes),
                (before_work.classify_books, work.classify_books)):
            measured = {}
            with Session(engine) as s, localcontext() as precision:
                precision.prec = 80
                started = perf_counter()
                counts = [calculate(s, 1, date(2026,m,1)) for m in (1,2)]
                s.commit()
                measured['mayor_repetido_segundos'] = round(perf_counter()-started, 3)
                measured['mayores'] = counts
                started = perf_counter()
                result = classify(s, date(2026,1,1), date(2026,2,1))
                measured['clasificacion_segundos'] = round(perf_counter()-started, 3)
                measured['filas_clasificadas'] = result['filas']
            results[name] = measured
        assert snapshot(engines[0]) == snapshot(engines[1]), 'Diferencia contable entre versiones'
        for name, engine, calculate in zip(('antes','despues'), engines,
                (before.recalcular_mayor_mes,current.recalcular_mayor_mes)):
            with Session(engine) as s, localcontext() as precision:
                precision.prec = 80
                s.execute(text('DELETE FROM erp_libro_mayor WHERE periodo_anio=2026'))
                s.commit()
                started = perf_counter()
                for month in (1,2): calculate(s, 1, date(2026,month,1))
                s.commit()
                results[name]['mayor_nuevo_segundos'] = round(perf_counter()-started, 3)
        assert snapshot(engines[0]) == snapshot(engines[1]), 'Diferencia en altas del Mayor'
        print(json.dumps({'empresa':1,'periodos':['2026-01','2026-02'],
                          'comparacion_contable':'IDENTICA', 'resultados':results}, ensure_ascii=True))
    finally:
        for engine in engines: engine.dispose()
        with admin.begin() as c:
            for schema in schemas:
                assert schema.startswith('test_erp_perf_') and tag in schema
                c.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


if __name__ == '__main__':
    main()
