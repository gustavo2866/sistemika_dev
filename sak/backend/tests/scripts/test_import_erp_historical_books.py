"""Integración PostgreSQL en tablas TEMPORALES; nunca modifica libros reales.

Ejecutar explícitamente con HISTORICAL_IMPORT_TEST_DB_URL configurada.
"""
import os
from datetime import date, datetime, timezone
from decimal import Decimal

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from app.services import erp_historical_import_service as service


@pytest.fixture
def connections(monkeypatch):
    url = os.getenv("HISTORICAL_IMPORT_TEST_DB_URL")
    if not url:
        pytest.skip("Requiere PostgreSQL explícito para tablas temporales")
    monkeypatch.setattr(service, "SOURCE_SCHEMA", "pg_temp")
    monkeypatch.setattr(service, "DEST_SCHEMA", "pg_temp")
    # Las tablas temporales de pruebas viven entre transacciones; necesitan
    # conexiones directas, no PgBouncer en modo transaction pooling.
    options = conninfo_to_dict(url)
    options["host"] = options.get("host", "").replace("-pooler.", ".")
    with psycopg.connect(**options) as source, psycopg.connect(**options) as destination:
        for book, fields in service.BOOKS.items():
            table = f"erp_libro_{book}"
            destination.execute(sql.SQL(
                "CREATE TEMP TABLE {} (LIKE public.{} INCLUDING CONSTRAINTS INCLUDING INDEXES)"
            ).format(sql.Identifier(table), sql.Identifier(table)))
            destination.execute(sql.SQL("CREATE TEMP SEQUENCE {}").format(sql.Identifier(f"hist_{book}_id_seq")))
            destination.execute(sql.SQL("ALTER TABLE {} ALTER COLUMN id SET DEFAULT nextval({})").format(
                sql.Identifier(table), sql.Literal(f"pg_temp.hist_{book}_id_seq")))
            expressions = [sql.SQL("source_id AS id") if f == "source_id" else sql.Identifier(f) for f in fields]
            source.execute(sql.SQL("CREATE TEMP TABLE {} AS SELECT {} FROM public.{} WITH NO DATA").format(
                sql.Identifier(f"libro_{book}"), sql.SQL(", ").join(expressions), sql.Identifier(table)))
        source.commit()
        destination.commit()
        yield source, destination


def seed(source, book, source_id, *, year=2024, company=3, level="subcuenta"):
    data = {
        "source_id": source_id, "empresa_id": company, "fecha": date(year, 1, 1),
        "periodo_anio": year, "periodo_mes": 1, "tipo_asiento": "40",
        "nro_asiento": "1", "nro_renglon": "1", "cuenta_codigo": 1,
        "debe": Decimal("10.123"), "haber": Decimal("-2.123"),
        "descripcion": "fila sin corregir", "tipo_subcuenta": None,
        "nro_subcuenta": "001", "centro_costo": None,
        "cargado_en": datetime(2024, 1, 1, tzinfo=timezone.utc), "archivo_origen": None,
        "nivel": level, "total_debe": Decimal("10.123"),
        "total_haber": Decimal("-2.123"), "saldo_periodo": Decimal("999"),
        "saldo_anterior": Decimal("100"), "saldo_acumulado": Decimal("-7"),
        "recalculado_en": datetime(2024, 1, 1, tzinfo=timezone.utc), "fecha_periodo": date(year, 1, 1),
    }
    fields = service.BOOKS[book]
    columns = ["id" if f == "source_id" else f for f in fields]
    source.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(f"libro_{book}"), service._columns(columns),
        sql.SQL(", ").join(sql.Placeholder() for _ in fields)), [data[f] for f in fields])


def test_direct_copy_repeated_rows_all_companies_no_accounting_corrections(connections):
    source, destination = connections
    seed(source, "diario", 1, company=3)
    seed(source, "diario", 2, company=3)  # Mismo asiento/renglón: conservar ambas.
    seed(source, "diario", 3, year=2026)
    seed(source, "mayor", 10, company=4)
    seed(source, "mayor", 11, level="cuenta")
    source.commit()
    result = service.copy_historical_books(source, destination, progress=lambda _: None)
    assert result["libros"]["diario"]["destino"] == 2
    assert destination.execute("SELECT empresa_id,debe,haber FROM erp_libro_diario ORDER BY source_id").fetchall() == [
        (3, Decimal("10.123"), Decimal("-2.123")), (3, Decimal("10.123"), Decimal("-2.123"))]
    assert destination.execute("SELECT source_id,empresa_id,saldo_periodo,saldo_acumulado FROM erp_libro_mayor").fetchall() == [
        (10, 4, Decimal("999"), Decimal("-7"))]
    before = destination.execute("SELECT id FROM erp_libro_diario ORDER BY id").fetchall()
    destination.commit()
    repeated = service.copy_historical_books(source, destination, progress=lambda _: None)
    assert repeated["libros"]["diario"]["insertados_o_modificados"] == 0
    assert destination.execute("SELECT id FROM erp_libro_diario ORDER BY id").fetchall() == before


def test_failure_in_mayor_rolls_back_diario_too(connections):
    source, destination = connections
    seed(source, "diario", 1)
    seed(source, "mayor", 10)
    source.commit()
    service.copy_historical_books(source, destination, progress=lambda _: None)
    # La restricción existe solo en destino, no en staging: el fallo ocurre
    # al aplicar el Mayor, después de haber sustituido las filas del Diario.
    destination.execute("ALTER TABLE erp_libro_mayor ADD CONSTRAINT historical_test_failure CHECK (centro_costo IS NULL)")
    destination.commit()
    source.execute("DELETE FROM libro_diario")
    seed(source, "diario", 2)
    source.execute("UPDATE libro_mayor SET centro_costo='X'")
    source.commit()
    with pytest.raises(psycopg.errors.CheckViolation):
        service.copy_historical_books(source, destination, progress=lambda _: None)
    assert destination.execute("SELECT source_id FROM erp_libro_diario").fetchall() == [(1,)]
    assert destination.execute("SELECT centro_costo FROM erp_libro_mayor").fetchall() == [(None,)]


def test_replaces_only_history_and_keeps_other_periods(connections):
    source, destination = connections
    seed(source, "diario", 1)
    seed(source, "mayor", 10)
    source.commit()
    service.copy_historical_books(source, destination, progress=lambda _: None)
    destination.execute("UPDATE erp_libro_diario SET periodo_anio=2026 WHERE source_id=1")
    destination.commit()
    # Colisión con un ID fuera del histórico: detener y no cambiar 2026.
    with pytest.raises(ValueError, match="otro período"):
        service.copy_historical_books(source, destination, progress=lambda _: None)
    assert destination.execute("SELECT periodo_anio FROM erp_libro_diario").fetchone() == (2026,)


def test_selected_companies_preserve_other_companies_and_other_years(connections):
    source, destination = connections
    for book in service.BOOKS:
        for company in (1, 2, 3, 4, 5):
            seed(source, book, company, company=company)
    source.commit()
    service.copy_historical_books(source, destination, progress=lambda _: None)
    for book in service.BOOKS:
        destination.execute(sql.SQL("UPDATE {} SET centro_costo='LOCAL' WHERE empresa_id IN (3,4)")
                            .format(sql.Identifier('erp_libro_' + book)))
        seed(source, book, 60, year=2026, company=1)
        source.execute(sql.SQL("DELETE FROM {} WHERE empresa_id=2").format(sql.Identifier('libro_' + book)))
        seed(source, book, 11, company=1)
    source.commit()
    destination.commit()
    result = service.copy_historical_books(source, destination, company_ids=[1, 2, 5], progress=lambda _: None)
    assert result['empresas'] == [1, 2, 5]
    for book in service.BOOKS:
        rows = destination.execute(sql.SQL("SELECT source_id,empresa_id,centro_costo FROM {} ORDER BY source_id")
                                   .format(sql.Identifier('erp_libro_' + book))).fetchall()
        assert rows == [(1, 1, None), (3, 3, 'LOCAL'), (4, 4, 'LOCAL'), (5, 5, None), (11, 1, None)]
        assert result['libros'][book]['destino'] == 3
        assert result['libros'][book]['eliminados'] == 1
        assert result['libros'][book]['diferencias'] == 0
