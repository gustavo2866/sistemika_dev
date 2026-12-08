"""Copia directa 2024-2025: sin filtros operativos ni recálculo contable."""
from __future__ import annotations

from collections.abc import Callable

from psycopg import sql

SOURCE_SCHEMA = "public"
DEST_SCHEMA = "public"
YEARS = (2024, 2025)
BOOKS = {
    "diario": (
        "source_id", "empresa_id", "fecha", "periodo_anio", "periodo_mes",
        "tipo_asiento", "nro_asiento", "nro_renglon", "cuenta_codigo", "debe",
        "haber", "descripcion", "tipo_subcuenta", "nro_subcuenta", "centro_costo",
        "cargado_en", "archivo_origen",
    ),
    "mayor": (
        "source_id", "empresa_id", "periodo_anio", "periodo_mes", "nivel",
        "cuenta_codigo", "tipo_subcuenta", "nro_subcuenta", "centro_costo",
        "total_debe", "total_haber", "saldo_periodo", "saldo_acumulado",
        "recalculado_en", "saldo_anterior", "fecha_periodo",
    ),
}


def _columns(fields, alias=None):
    return sql.SQL(", ").join(
        sql.Identifier(alias, field) if alias else sql.Identifier(field)
        for field in fields
    )


def copy_historical_books(source, destination, *, company_ids=None, progress: Callable[[str], None] = print):
    """Reemplaza ambos libros históricos en UNA transacción de destino.

    Las conexiones deben llegar sin una transacción activa. El origen siempre es
    de solo lectura. No modifica maestros, períodos Cash, presupuestos ni 2026+.
    """
    companies = None if company_ids is None else sorted(set(company_ids))
    if companies is not None and (not companies or any(type(value) is not int or value <= 0 for value in companies)):
        raise ValueError("Seleccionar empresas válidas")
    if source.info.transaction_status or destination.info.transaction_status:
        raise ValueError("La carga necesita conexiones sin una transacción activa")
    params = (companies,) if companies is not None else ()
    source_filter = sql.SQL("AND empresa_id = ANY(%s)") if companies is not None else sql.SQL("")
    destination_filter = sql.SQL("AND t.empresa_id = ANY(%s)") if companies is not None else sql.SQL("")
    result = {"anios": list(YEARS), "empresas": companies, "libros": {}}
    with source.transaction(), destination.transaction():
        source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        destination.execute("SET LOCAL lock_timeout = '15s'")
        # Bloquear escrituras concurrentes, manteniendo disponibles las lecturas.
        for book in BOOKS:
            destination.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
                sql.Identifier(DEST_SCHEMA, f"erp_libro_{book}")))

        # Leer todo el origen antes de sustituir cualquier fila de negocio.
        for book, fields in BOOKS.items():
            table = sql.Identifier(DEST_SCHEMA, f"erp_libro_{book}")
            stage = sql.Identifier(f"hist_stage_{book}")
            destination.execute(sql.SQL(
                "CREATE TEMP TABLE {} ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA"
            ).format(stage, _columns(fields), table))
            selection = sql.SQL(", ").join(
                sql.SQL("id AS source_id") if field == "source_id" else sql.Identifier(field)
                for field in fields
            )
            query = sql.SQL(
                "SELECT {} FROM {} WHERE periodo_anio IN (2024, 2025) {} {} ORDER BY id"
            ).format(selection, sql.Identifier(SOURCE_SCHEMA, f"libro_{book}"),
                     sql.SQL("AND nivel = 'subcuenta'" if book == "mayor" else ""), source_filter)
            read = 0
            with source.cursor(name=f"historical_{book}") as cursor:
                cursor.itersize = 5000
                cursor.execute(query, params)
                with destination.cursor() as dest_cursor, dest_cursor.copy(
                    sql.SQL("COPY {} ({}) FROM STDIN").format(stage, _columns(fields))
                ) as copy:
                    for row in cursor:
                        copy.write_row(row)
                        read += 1
                        if read % 50000 == 0:
                            progress(f"{book}: {read} filas leídas")
            destination.execute(sql.SQL("CREATE UNIQUE INDEX ON {} (source_id)").format(stage))
            progress(f"{book}: lectura completa, {read} filas")
            result["libros"][book] = {"origen": read}

        for book, fields in BOOKS.items():
            table = sql.Identifier(DEST_SCHEMA, f"erp_libro_{book}")
            stage = sql.Identifier(f"hist_stage_{book}")
            # Un ID de origen no puede sobrescribir un período ajeno al histórico.
            collision = destination.execute(sql.SQL(
                "SELECT t.source_id FROM {} t JOIN {} s USING (source_id) "
                "WHERE t.periodo_anio NOT IN (2024, 2025) OR t.empresa_id IS DISTINCT FROM s.empresa_id LIMIT 1"
            ).format(table, stage)).fetchone()
            if collision:
                raise ValueError(f"{book}: source_id {collision[0]} pertenece a otro período local")

            # Mantener los IDs y atributos locales de filas ya importadas.
            # Avanzar secuencias atrasadas solo si hace falta; nunca retrocederlas.
            sequence = destination.execute(
                "SELECT pg_get_serial_sequence(%s, 'id')",
                (f"{DEST_SCHEMA}.erp_libro_{book}",),
            ).fetchone()[0]
            if sequence:
                maximum = destination.execute(sql.SQL("SELECT COALESCE(MAX(id), 0) FROM {}").format(table)).fetchone()[0]
                next_id = destination.execute("SELECT nextval(%s::regclass)", (sequence,)).fetchone()[0]
                if next_id <= maximum:
                    destination.execute("SELECT setval(%s::regclass, %s)", (sequence, maximum))

            removed = destination.execute(sql.SQL(
                "DELETE FROM {} t WHERE t.periodo_anio IN (2024, 2025) {} "
                "AND NOT EXISTS (SELECT 1 FROM {} s WHERE s.source_id = t.source_id)"
            ).format(table, destination_filter, stage), params).rowcount
            updates = sql.SQL(", ").join(
                sql.SQL("{} = EXCLUDED.{}").format(sql.Identifier(field), sql.Identifier(field))
                for field in fields if field != "source_id"
            )
            changed = destination.execute(sql.SQL(
                "INSERT INTO {} AS t ({}, created_at, updated_at, version, es_obra) "
                "SELECT {}, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, false FROM {} "
                "ON CONFLICT (source_id) DO UPDATE SET {}, "
                "updated_at = CURRENT_TIMESTAMP, version = t.version + 1, deleted_at = NULL "
                "WHERE ROW({}) IS DISTINCT FROM ROW({}) OR t.deleted_at IS NOT NULL"
            ).format(table, _columns(fields), _columns(fields), stage, updates,
                     _columns(fields, "t"), _columns(fields, "excluded"))).rowcount

            count = destination.execute(sql.SQL(
                "SELECT COUNT(*) FROM {} t WHERE periodo_anio IN (2024, 2025) {}"
            ).format(table, destination_filter), params).fetchone()[0]
            differences = destination.execute(sql.SQL(
                "SELECT COUNT(*) FROM {} s LEFT JOIN {} t USING (source_id) "
                "WHERE t.source_id IS NULL OR ROW({}) IS DISTINCT FROM ROW({})"
            ).format(stage, table, _columns(fields, "s"), _columns(fields, "t"))).fetchone()[0]
            if differences or count != result["libros"][book]["origen"]:
                raise RuntimeError(f"{book}: la copia no coincide con el origen; se revierte toda la carga")
            groups = destination.execute(sql.SQL(
                "SELECT empresa_id, periodo_anio, COUNT(*) FROM {} "
                "GROUP BY empresa_id, periodo_anio ORDER BY empresa_id, periodo_anio"
            ).format(stage)).fetchall()
            result["libros"][book].update(
                destino=count, eliminados=removed, insertados_o_modificados=changed,
                diferencias=differences,
                empresas_anios=[{"empresa_id": c, "anio": y, "filas": n} for c, y, n in groups],
            )
            progress(f"{book}: {count} filas verificadas, sin diferencias")
        # El commit de destino ocurre al salir; cualquier excepción revierte AMBOS libros.
    return result
