"""Ejecución puntual autorizada: migraciones 8-10 y sus datos desde test."""
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from dotenv import dotenv_values
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
test_url = dotenv_values(ROOT / ".env")["DATABASE_URL"]
production_url = dotenv_values(ROOT / ".env.production.local")["DATABASE_URL"]
assert test_url != production_url
target = "20261111_cash_en_cierre"
expected = ["20261024_erp_cuenta_tipos", "20261024_lm_totales_act", target]


def connect(url):
    return psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://"), connect_timeout=15)


def columns(conn, table):
    with conn.cursor() as cur:
        cur.execute("""SELECT column_name FROM information_schema.columns
            WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position""", (table,))
        return [row[0] for row in cur.fetchall()]


def copy_and_verify(source, destination, table):
    names = columns(destination, table)
    assert set(names).issubset(columns(source, table)), f"Columnas incompatibles: {table}"
    table_sql = sql.Identifier("public", table)
    column_sql = sql.SQL(",").join(map(sql.Identifier, names))
    export = sql.SQL("COPY (SELECT {} FROM {} ORDER BY id) TO STDOUT (FORMAT BINARY)").format(column_sql, table_sql)
    restore = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT BINARY)").format(table_sql, column_sql)
    expected_hash = hashlib.sha256()
    with source.cursor() as origin, destination.cursor() as dest:
        with origin.copy(export) as reader, dest.copy(restore) as writer:
            for block in reader:
                expected_hash.update(block)
                writer.write(block)
    actual_hash = hashlib.sha256()
    with destination.cursor() as cur:
        with cur.copy(export) as reader:
            for block in reader:
                actual_hash.update(block)
        assert actual_hash.digest() == expected_hash.digest(), f"La copia no coincide: {table}"
        cur.execute(sql.SQL("SELECT count(*) FROM {}").format(table_sql))
        count = cur.fetchone()[0]
        cur.execute(sql.SQL("""SELECT setval(pg_get_serial_sequence(%s,'id'),
            COALESCE(max(id),1),count(*)>0) FROM {}""").format(table_sql), ("public." + table,))
    print(json.dumps({"tabla": table, "registros_copiados": count, "copia_exacta_verificada": True}), flush=True)
    return count


with connect(test_url) as source, connect(production_url) as check:
    source.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    source.read_only = True
    check.read_only = True
    with check.cursor() as cur:
        cur.execute("SELECT version_num FROM alembic_version")
        current = tuple(row[0] for row in cur.fetchall())
        assert current == ("20261024_erp_libro_mayor",), current
        cur.execute("SELECT count(*) FROM erp_libro_mayor")
        assert cur.fetchone()[0] == 0, "El Mayor de producción dejó de estar vacío"
    scripts = ScriptDirectory.from_config(Config("alembic.ini"))
    assert [r.revision for r in reversed(list(scripts.iterate_revisions(target, current)))] == expected
    with source.cursor() as cur:
        cur.execute("SELECT fecha_periodo,estado FROM erp_cash_periodos WHERE deleted_at IS NULL ORDER BY fecha_periodo")
        desired_periods = dict(cur.fetchall())
    with check.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM erp_cash_periodos ORDER BY id")
        old_periods = cur.fetchall()
    assert set(desired_periods) == {row["fecha_periodo"] for row in old_periods if row["deleted_at"] is None}
    backup_path = ROOT / "tmp" / ("prod_8_10_periodos_antes_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".json")
    backup_path.write_text(json.dumps({"revision": current, "periodos": old_periods}, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
    print("Respaldo de períodos guardado:", backup_path.name, flush=True)
    check.rollback()  # Liberar los bloqueos de lectura antes de ALTER TABLE.

    os.environ["DATABASE_URL"] = production_url
    command.upgrade(Config("alembic.ini"), target)

    with connect(production_url) as destination:
        with destination.cursor() as cur:
            cur.execute("SET LOCAL lock_timeout='15s'")
            cur.execute("LOCK TABLE erp_cuenta_tipos, erp_libro_mayor, erp_cash_periodos IN SHARE ROW EXCLUSIVE MODE")
            cur.execute("SELECT count(*) FROM erp_libro_mayor")
            assert cur.fetchone()[0] == 0
            # Esta tabla acaba de crearse; se sustituye el seed por el catálogo de test.
            cur.execute("DELETE FROM erp_cuenta_tipos")
        copy_and_verify(source, destination, "erp_cuenta_tipos")
        copy_and_verify(source, destination, "erp_libro_mayor")
        changed = []
        with destination.cursor() as cur:
            for month, state in desired_periods.items():
                cur.execute("""UPDATE erp_cash_periodos SET estado=%s,
                    cerrado_en=CASE WHEN %s='CERRADO' THEN COALESCE(cerrado_en,now()) ELSE NULL END,
                    cerrado_por_id=CASE WHEN %s='CERRADO' THEN cerrado_por_id ELSE NULL END,
                    updated_at=now(),version=version+1
                    WHERE fecha_periodo=%s AND deleted_at IS NULL AND estado IS DISTINCT FROM %s
                    RETURNING fecha_periodo""", (state, state, state, month, state))
                if cur.fetchone():
                    changed.append(month.isoformat())
            cur.execute("SELECT fecha_periodo,estado FROM erp_cash_periodos WHERE deleted_at IS NULL ORDER BY fecha_periodo")
            assert dict(cur.fetchall()) == desired_periods
            cur.execute("SELECT version_num FROM alembic_version")
            assert cur.fetchall() == [(target,)]
        print(json.dumps({"periodos_verificados": len(desired_periods), "periodos_actualizados": changed,
            "contadores_y_cotizaciones_no_copiados": True}), flush=True)
    print("COMMIT_DATOS_OK", target, flush=True)
