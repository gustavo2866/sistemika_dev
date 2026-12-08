"""Comprueba precisión e idempotencia ICC en PostgreSQL, en un esquema aislado."""
import os
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlmodel import Session, create_engine

from app.models.erp.indice import ErpIndice
from app.models.erp.libro_mayor import ErpLibroMayor
from app.services.erp_libro_mayor_index_service import update_libro_mayor_totals_by_icc


def test_pg_icc_rounds_before_comparing_and_preserves_unchanged_rows():
    value = os.getenv('ERP_ACTUALIZACION_TEST_DB_URL')
    if not value:
        pytest.skip('Requiere PostgreSQL explícito para esquema aislado')
    url = make_url(value)
    url = url.set(host=url.host.replace('-pooler.', '.'))
    admin = create_engine(url, poolclass=NullPool)
    schema = 'test_erp_icc_' + uuid.uuid4().hex
    with admin.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    target = create_engine(url, poolclass=NullPool,
                           connect_args={'options': f'-csearch_path={schema}'})
    try:
        ErpIndice.__table__.create(target)
        ErpLibroMayor.__table__.create(target)
        with Session(target) as session:
            row = ErpLibroMayor(empresa_id=1, periodo_anio=2024, periodo_mes=1,
                                nivel='subcuenta', cuenta_codigo=100,
                                total_debe=Decimal('1.0000006'), total_haber=Decimal('-1.0000006'))
            session.add_all([row,
                ErpIndice(codigo='ICC', fecha=date(2024, 1, 1), valor=3),
                ErpIndice(codigo='ICC', fecha=date(2026, 1, 1), valor=7)])
            session.commit()
            def update():
                return update_libro_mayor_totals_by_icc(session, periodo_destino=date(2026, 1, 1))
            assert update()['rows_updated'] == 1
            session.refresh(row)
            assert row.total_debe_actualizado == Decimal('2.333335')
            assert row.total_haber_actualizado == Decimal('-2.333335')
            stamp, version = row.updated_at, row.version
            assert update()['rows_updated'] == 0
            session.refresh(row)
            assert (row.updated_at, row.version) == (stamp, version)
            # A base change that rounds to the same six-decimal amount also skips writes.
            row.total_debe = Decimal('1.00000061')
            session.add(row)
            session.commit()
            assert update()['rows_updated'] == 0
            indexes = session.exec(text('SELECT indexname FROM pg_indexes WHERE schemaname=:schema')
                                   .bindparams(schema=schema)).scalars().all()
            assert 'idx_erp_libro_mayor_empresa_periodo' in indexes
    finally:
        target.dispose()
        assert schema.startswith('test_erp_icc_') and len(schema) == 45
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
