"""Backfill y reversión sin pérdida de configuración ni importes."""
import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError


@pytest.mark.parametrize("database", ["sqlite", "postgresql"])
def test_migration_preserves_configuration_and_rejects_lossy_downgrade(database):
    url = "sqlite://" if database == "sqlite" else os.getenv("MIGRATION_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Definir MIGRATION_TEST_DATABASE_URL para verificar PostgreSQL")
    engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://"))
    path = Path(__file__).resolve().parents[2] / "alembic/versions/06b0df558156_cash_multiple_relational_references.py"
    spec = importlib.util.spec_from_file_location("multiple_cash_references", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            if database == "postgresql":
                schema = "test_cash_multi_" + uuid4().hex
                connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
                connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}", public')
            else:
                connection.exec_driver_sql("PRAGMA foreign_keys = ON")
            connection.exec_driver_sql("""CREATE TABLE erp_cash_cuentas (
                id integer primary key, cuenta_cash_referencia_id integer REFERENCES erp_cash_cuentas(id),
                porcentaje numeric(12,6))""")
            connection.exec_driver_sql("INSERT INTO erp_cash_cuentas VALUES (1,NULL,NULL),(2,1,2.123456),(3,NULL,NULL)")
            connection.exec_driver_sql("CREATE TABLE erp_cash_proyectado (importe_proyectado numeric(18,2))")
            connection.exec_driver_sql("INSERT INTO erp_cash_proyectado VALUES (123.45)")
            before = connection.exec_driver_sql("SELECT * FROM erp_cash_cuentas ORDER BY id").all()
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                assert connection.exec_driver_sql("SELECT * FROM erp_cash_cuentas ORDER BY id").all() == before
                assert connection.exec_driver_sql("SELECT * FROM erp_cash_cuenta_referencias").all() == [(2, 1)]
                for sql in (
                    "INSERT INTO erp_cash_cuenta_referencias VALUES (2,1)",
                    "INSERT INTO erp_cash_cuenta_referencias VALUES (2,999)",
                ):
                    with pytest.raises(IntegrityError), connection.begin_nested():
                        connection.exec_driver_sql(sql)
                connection.exec_driver_sql("INSERT INTO erp_cash_cuenta_referencias VALUES (2,3)")
                with pytest.raises(RuntimeError, match="múltiples"):
                    migration.downgrade()
                assert connection.exec_driver_sql("SELECT count(*) FROM erp_cash_cuenta_referencias").scalar_one() == 2
                connection.exec_driver_sql("DELETE FROM erp_cash_cuenta_referencias WHERE cuenta_cash_referencia_id=3")
                migration.downgrade()
                assert connection.exec_driver_sql("SELECT * FROM erp_cash_cuentas ORDER BY id").all() == before
                assert float(connection.exec_driver_sql("SELECT importe_proyectado FROM erp_cash_proyectado").scalar_one()) == 123.45
        finally:
            transaction.rollback()
    engine.dispose()
