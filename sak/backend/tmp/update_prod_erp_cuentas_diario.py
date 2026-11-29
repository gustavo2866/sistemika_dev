"""Copy test ERP accounts and journal into production without deleting exclusive rows."""
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from psycopg import sql
from compare_erp_data import connect

ROOT = Path(__file__).resolve().parents[1]
TABLES = ['erp_cuentas', 'erp_libro_diario']


def export(conn, query, path):
    digest = hashlib.sha256()
    with path.open('wb') as output, conn.cursor().copy(query) as copy:
        for block in copy:
            output.write(block)
            digest.update(block)
    return digest.hexdigest()


def main():
    folder = ROOT / 'tmp' / ('prod_erp_update_' + datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir()
    report = {'backup_directory': str(folder), 'tables': {}}
    columns = {}
    with connect('.env') as source:
        for table in TABLES:
            columns[table] = [r[0] for r in source.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position", (table,))]
            query = sql.SQL('COPY (SELECT {} FROM public.{} ORDER BY id) TO STDOUT (FORMAT BINARY)').format(sql.SQL(',').join(map(sql.Identifier, columns[table])), sql.Identifier(table))
            export(source, query, folder / (table + '_test.bin'))
    with connect('.env.production.local') as prod:
        prod.rollback()
        prod.read_only = False
        prod.execute("SET LOCAL lock_timeout = '15s'")
        prod.execute("SET LOCAL statement_timeout = '180s'")
        for table in TABLES:
            stage = 'stage_' + table
            prod.execute(sql.SQL('CREATE TEMP TABLE {} (LIKE public.{}) ON COMMIT DROP').format(sql.Identifier(stage), sql.Identifier(table)))
            with (folder / (table + '_test.bin')).open('rb') as data, prod.cursor().copy(sql.SQL('COPY {} ({}) FROM STDIN (FORMAT BINARY)').format(sql.Identifier(stage), sql.SQL(',').join(map(sql.Identifier, columns[table])))) as copy:
                while block := data.read(1024 * 1024):
                    copy.write(block)
        prod.execute('LOCK TABLE public.erp_cuentas, public.erp_libro_diario IN SHARE ROW EXCLUSIVE MODE')
        if prod.execute('SELECT count(*) FROM stage_erp_cuentas s JOIN erp_cuentas p ON s.cod_cuenta=p.cod_cuenta WHERE s.id<>p.id').fetchone()[0]:
            raise RuntimeError('Account codes have different local IDs; explicit mapping required')
        for table in TABLES:
            stage = 'stage_' + table
            key = 'id' if table == 'erp_cuentas' else 'source_id'
            if prod.execute(sql.SQL('SELECT count(*)-count(DISTINCT {}) FROM {}').format(sql.Identifier(key), sql.Identifier(stage))).fetchone()[0]:
                raise RuntimeError('Duplicate source keys: ' + table)
            before = prod.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]
            backup = export(prod, sql.SQL('COPY (SELECT {} FROM public.{} ORDER BY id) TO STDOUT (FORMAT BINARY)').format(sql.SQL(',').join(map(sql.Identifier, columns[table])), sql.Identifier(table)), folder / (table + '_production_before.bin'))
            extra_query = sql.SQL("SELECT count(*), md5(COALESCE(string_agg(md5(to_jsonb(p)::text),'' ORDER BY p.id),'')) FROM {} p WHERE NOT EXISTS (SELECT 1 FROM {} s WHERE s.{}=p.{})").format(sql.Identifier(table), sql.Identifier(stage), sql.Identifier(key), sql.Identifier(key))
            extras_before = prod.execute(extra_query).fetchone()
            names = [c for c in columns[table] if c != 'id']
            name_sql = sql.SQL(',').join(map(sql.Identifier, names))
            selected = sql.SQL(',').join(sql.SQL('s.{}').format(sql.Identifier(c)) for c in names)
            updated = prod.execute(sql.SQL('UPDATE {} p SET ({}) = ({}) FROM {} s WHERE p.{}=s.{} AND (to_jsonb(p)-\'id\') IS DISTINCT FROM (to_jsonb(s)-\'id\')').format(sql.Identifier(table), name_sql, selected, sql.Identifier(stage), sql.Identifier(key), sql.Identifier(key))).rowcount
            if table == 'erp_cuentas':
                insert_cols = sql.SQL(',').join(map(sql.Identifier, columns[table]))
                insert_select = sql.SQL(',').join(sql.SQL('s.{}').format(sql.Identifier(c)) for c in columns[table])
            else:
                insert_cols = sql.SQL('id,{}').format(name_sql)
                insert_select = sql.SQL('(SELECT COALESCE(max(id),0) FROM {}) + row_number() OVER (ORDER BY s.source_id),{}').format(sql.Identifier(table), selected)
            inserted = prod.execute(sql.SQL('INSERT INTO {} ({}) SELECT {} FROM {} s WHERE NOT EXISTS (SELECT 1 FROM {} p WHERE p.{}=s.{})').format(sql.Identifier(table), insert_cols, insert_select, sql.Identifier(stage), sql.Identifier(table), sql.Identifier(key), sql.Identifier(key))).rowcount
            mismatch = prod.execute(sql.SQL("SELECT count(*) FROM {} s LEFT JOIN {} p ON p.{}=s.{} WHERE p.id IS NULL OR (to_jsonb(p)-'id') IS DISTINCT FROM (to_jsonb(s)-'id')").format(sql.Identifier(stage), sql.Identifier(table), sql.Identifier(key), sql.Identifier(key))).fetchone()[0]
            extras_after = prod.execute(extra_query).fetchone()
            if mismatch or extras_after != extras_before:
                raise RuntimeError('Verification failed for ' + table)
            count = prod.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]
            prod.execute("SELECT setval(pg_get_serial_sequence(%s,'id'), GREATEST((SELECT last_value FROM pg_sequences WHERE schemaname='public' AND sequencename=split_part(pg_get_serial_sequence(%s,'id'),'.',2)), (SELECT max(id) FROM " + table + ")), true)", (table, table))
            report['tables'][table] = {'before': before, 'inserted': inserted, 'updated': updated, 'after': count, 'exclusive_production_preserved': extras_before[0], 'mismatches_with_test': mismatch, 'backup_sha256': backup, 'columns': columns[table]}
        (folder / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    report['committed'] = True
    (folder / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
