"""Prueba real PostgreSQL en un esquema aislado, sin tocar libros de negocio."""
import csv
import os
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlmodel import Session, create_engine, select

from app.models.erp.cuenta import ErpCuenta
from app.models.erp.empresa import ErpEmpresa
from app.models.erp.libro_diario import ErpLibroDiario
from app.models.erp.libro_mayor import ErpLibroMayor
from app.services import erp_actualizacion_service as service
from app.services.erp_actualizacion_csv import HEADER


@pytest.fixture
def pg_target():
    value = os.getenv("ERP_ACTUALIZACION_TEST_DB_URL")
    if not value:
        pytest.skip("Requiere PostgreSQL explícito; crea un esquema aislado")
    url = make_url(value)
    url = url.set(host=url.host.replace("-pooler.", "."))
    admin = create_engine(url, poolclass=NullPool)
    schema = "test_actualizacion_" + uuid.uuid4().hex
    tables = ("erp_cuentas", "erp_empresas", "erp_libro_diario", "erp_libro_mayor",
              "erp_actualizaciones", "erp_actualizaciones_periodos")
    with admin.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{schema}"'))
        for table in tables:
            # LIKE no copia FK a maestros de negocio, sí restricciones e índices.
            c.execute(text(f'CREATE TABLE "{schema}"."{table}" (LIKE public."{table}" INCLUDING ALL)'))
            sequence = f"{schema}.{table}_test_seq"
            c.execute(text(f'CREATE SEQUENCE "{schema}"."{table}_test_seq"'))
            c.execute(text(f'ALTER TABLE "{schema}"."{table}" ALTER COLUMN id '
                           f"SET DEFAULT nextval('{sequence}')"))
    target = create_engine(url, poolclass=NullPool, connect_args={"options": f"-csearch_path={schema}"})
    try:
        with Session(target) as s:
            s.add(ErpEmpresa(empresa_id=1, empresa_nombre="Prueba aislada"))
            s.add(ErpCuenta(nro_cuenta=100, descripcion="Cuenta", cod_cuenta="1.01.02.002", tipo="Activo"))
            s.add(ErpLibroMayor(source_id=10, empresa_id=1, periodo_anio=2025, periodo_mes=12,
                nivel="subcuenta", cuenta_codigo=100, saldo_acumulado=Decimal(100)))
            s.commit()
        yield target
    finally:
        target.dispose()
        # El nombre es generado aquí; nunca proviene del usuario o de una variable de entorno.
        assert schema.startswith("test_actualizacion_") and len(schema) == 51
        with admin.begin() as c:
            c.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def _csv(tmp_path):
    path = tmp_path / "diario.csv"
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output, delimiter=";")
        writer.writerow([*HEADER, ""])
        for month in (1, 2):
            for _ in range(2):
                row = [""] * 22
                for index, value in {0: f"01/{month:02d}/2026", 1: "1", 2: "1", 3: "1",
                                     6: "100", 19: "10,125", 20: "-0,125"}.items():
                    row[index] = value
                writer.writerow([*row, ""])
    return path


def test_postgres_copy_recalculation_and_month_rollback(pg_target, tmp_path, monkeypatch):
    with Session(pg_target) as s:
        account = s.exec(select(ErpCuenta)).one()
        account.deleted_at = datetime.now(timezone.utc)
        account.activo = False
        account.estado_clasificacion = "COMPLETA"
        s.add(account); s.commit()
    original = service.recalcular_mayor_mes
    def fail(session, company, month):
        result = original(session, company, month)
        if month == date(2026, 2, 1):
            raise RuntimeError("Fallo después del flush del Mayor")
        return result
    monkeypatch.setattr(service, "recalcular_mayor_mes", fail)
    with pytest.raises(service.ActualizacionError) as error:
        service.actualizar_erp(pg_target, 1, "2026-01", "2026-02", _csv(tmp_path), archive_dir=tmp_path / "archive")
    with Session(pg_target) as s:
        january = s.exec(select(ErpLibroDiario)).all()
        assert len(january) == 2 and all(r.periodo_mes == 1 and r.source_id is None for r in january)
        january_ids = {r.id for r in january}
        assert s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026)).one().saldo_acumulado == 120
    monkeypatch.setattr(service, "recalcular_mayor_mes", original)
    report = service.reanudar_actualizacion(pg_target, error.value.resultado["ejecucion_id"])
    assert report["estado"] == "COMPLETA"
    with Session(pg_target) as s:
        rows = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026).order_by(ErpLibroMayor.periodo_mes)).all()
        assert [r.saldo_acumulado for r in rows] == [120, 140]
        assert {r.id for r in s.exec(select(ErpLibroDiario).where(ErpLibroDiario.periodo_mes == 1))} == january_ids
        assert s.exec(select(ErpLibroMayor.source_id).where(ErpLibroMayor.periodo_anio == 2025)).one() == 10
        account = s.exec(select(ErpCuenta)).one()
        assert account.deleted_at is None and account.activo
        assert account.estado_clasificacion == "PENDIENTE_REACTIVADA"


def test_postgres_rejects_parallel_active_run(pg_target):
    from app.models.erp.actualizacion import ErpActualizacion
    with Session(pg_target) as s:
        s.add(ErpActualizacion(empresa_id=1, periodo_desde=date(2026, 1, 1),
                              periodo_hasta=date(2026, 1, 1), tipo="RECALCULO"))
        s.commit()
    with pytest.raises(ValueError, match="ejecutándose"):
        service.recalcular_mayor(pg_target, 1, "2026-01", "2026-01")


def test_pg_bulk_major_preserves_decimal_precision_normalized_keys_and_identity(pg_target):
    with Session(pg_target) as s, localcontext() as precision:
        precision.prec = 80
        opening = s.exec(select(ErpLibroMayor)).one()
        opening.tipo_subcuenta, opening.nro_subcuenta, opening.centro_costo = '\tA\n', ' 0 ', '\u00a0100\u3000'
        s.add_all([opening, ErpLibroMayor(empresa_id=1, periodo_anio=2025, periodo_mes=12,
            nivel='subcuenta', cuenta_codigo=100, tipo_subcuenta='A', centro_costo='100', saldo_acumulado=20)])
        existing = ErpLibroMayor(empresa_id=1, periodo_anio=2026, periodo_mes=1,
            nivel='subcuenta', cuenta_codigo=100, tipo_subcuenta='A ', nro_subcuenta='0', centro_costo='100',
            total_debe_actualizado=999, saldo_acumulado=999)
        duplicate = ErpLibroMayor(empresa_id=1, periodo_anio=2026, periodo_mes=1,
            nivel='subcuenta', cuenta_codigo=100, tipo_subcuenta='A', centro_costo='100')
        debit, credit = Decimal('1.123456789123456789123456789'), Decimal('-0.000000000000000000000000001')
        s.add_all([existing, duplicate, *[
            ErpLibroDiario(empresa_id=1, fecha=date(2026,1,1), periodo_anio=2026, periodo_mes=1,
                cuenta_codigo=100, tipo_subcuenta=' A ', nro_subcuenta=sub, centro_costo='\t100\n',
                debe=debit, haber=credit) for sub in ('0', None)]])
        s.commit(); saved_id = existing.id
        assert service.recalcular_mayor_mes(s, 1, date(2026,1,1)) == 1
        s.commit()
        row = s.exec(select(ErpLibroMayor).where(ErpLibroMayor.periodo_anio == 2026)).one()
        assert row.id == saved_id and row.nro_subcuenta is None
        assert row.tipo_subcuenta == 'A' and row.centro_costo == '100'
        assert row.total_debe == 2*debit and row.total_haber == 2*credit
        assert row.saldo_anterior == 120 and row.saldo_acumulado == 120 + 2*debit + 2*credit
        assert row.total_debe_actualizado is None
        saved = row.version, row.updated_at, row.recalculado_en
        service.recalcular_mayor_mes(s, 1, date(2026,1,1)); s.commit(); s.refresh(row)
        assert (row.version, row.updated_at, row.recalculado_en) == saved


def test_pg_classification_normalizes_centers_and_preserves_unchanged_audit(pg_target):
    from app.services.erp_sync_local_consumers import classify_books
    with Session(pg_target) as s:
        # Solo se necesitan estos campos del maestro; sin FK a datos de negocio.
        s.execute(text('CREATE TABLE proyectos (id integer, centro_costo integer, deleted_at timestamp)'))
        s.execute(text('INSERT INTO proyectos VALUES (1,100,NULL),(2,200,now()),(3,0,NULL)'))
        rows = [ErpLibroDiario(empresa_id=1, fecha=date(2026,1,1), periodo_anio=2026, periodo_mes=1,
            cuenta_codigo=100, centro_costo=c, es_obra=initial) for c, initial in
            [('\u00a0100\u3000',False), ('200',True), ('0',True), (None,True), ('0100',True)]]
        s.add_all(rows); s.commit()
        classify_books(s, date(2026,1,1), date(2026,1,1))
        s.expire_all()
        assert [s.get(ErpLibroDiario,r.id).es_obra for r in rows] == [True,False,False,False,False]
        saved = [(r.id,r.version,r.updated_at) for r in rows]
        classify_books(s, date(2026,1,1), date(2026,1,1))
        s.expire_all()
        assert [(r.id,r.version,r.updated_at) for r in rows] == saved
