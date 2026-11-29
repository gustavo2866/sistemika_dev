"""One-shot CASH update from test, with binary backups and transactional checks."""
import json
from datetime import UTC, datetime
from psycopg import sql
from compare_erp_data import connect, ROOT
from update_prod_erp_cuentas_diario import export

TABLES = ['metodo_proyeccion', 'metodo_proyeccion_detalle', 'erp_cash_cuentas',
          'erp_cash_cuenta_referencias', 'erp_cash_map', 'erp_cash_subctas',
          'erp_cash_pendientes_input', 'erp_cash_diarios', 'erp_cash_saldos',
          'erp_cash_proyectado', 'erp_cash_periodos']
SALDO_KEY = ['empresa_id', 'periodo_anio', 'periodo_mes', 'nivel', 'cuenta_codigo',
             'tipo_subcuenta', 'nro_subcuenta', 'centro_costo']
EXPECTED = {'metodo_proyeccion': 2, 'metodo_proyeccion_detalle': 0,
            'erp_cash_cuentas': 0, 'erp_cash_cuenta_referencias': 0, 'erp_cash_map': 0,
            'erp_cash_subctas': 0, 'erp_cash_pendientes_input': 0, 'erp_cash_diarios': 0,
            'erp_cash_saldos': 17200, 'erp_cash_proyectado': 0, 'erp_cash_periodos': 24}


def ident(name):
    return sql.Identifier(name)


def fields(names, alias=None):
    return sql.SQL(',').join(sql.SQL('{}.{}').format(ident(alias), ident(c)) if alias else ident(c) for c in names)


def main():
    folder = ROOT / 'tmp' / ('prod_cash_update_' + datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir()
    report = {'backup_directory': str(folder), 'tables': {}, 'committed': False}
    metadata = {}
    with connect('.env') as source:
        for table in TABLES:
            cols = source.execute("SELECT column_name,is_generated FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position", (table,)).fetchall()
            all_cols = [c for c, _ in cols]
            writable = [c for c, generated in cols if generated == 'NEVER']
            metadata[table] = (all_cols, writable)
            query = sql.SQL('COPY (SELECT {} FROM {} ORDER BY {}) TO STDOUT (FORMAT BINARY)').format(fields(writable), ident(table), fields(['id'] if 'id' in writable else writable))
            export(source, query, folder / (table + '_test.bin'))
    with connect('.env.production.local') as prod:
        prod.rollback()
        prod.read_only = False
        prod.execute("SET LOCAL lock_timeout = '15s'")
        prod.execute("SET LOCAL statement_timeout = '180s'")
        for table in TABLES:
            stage = 'stage_' + table
            prod.execute(sql.SQL('CREATE TEMP TABLE {} (LIKE {} INCLUDING GENERATED) ON COMMIT DROP').format(ident(stage), ident(table)))
            with (folder / (table + '_test.bin')).open('rb') as data, prod.cursor().copy(sql.SQL('COPY {} ({}) FROM STDIN (FORMAT BINARY)').format(ident(stage), fields(metadata[table][1]))) as copy:
                while block := data.read(1024 * 1024):
                    copy.write(block)
            prod.execute(sql.SQL('ANALYZE {}').format(ident(stage)))
        prod.execute(sql.SQL('LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE').format(fields(sorted(TABLES))))
        for table in TABLES:
            count = prod.execute(sql.SQL('SELECT count(*) FROM {}').format(ident(table))).fetchone()[0]
            if count != EXPECTED[table]:
                raise RuntimeError('Production changed since review: ' + table)
            all_cols, writable = metadata[table]
            digest = export(prod, sql.SQL('COPY (SELECT {} FROM {} ORDER BY {}) TO STDOUT (FORMAT BINARY)').format(fields(all_cols), ident(table), fields(['id'] if 'id' in all_cols else all_cols)), folder / (table + '_production_before.bin'))
            report['tables'][table] = {'before': count, 'backup_sha256': digest, 'columns': all_cols, 'writable_columns': writable}
        (folder / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')

        for table in TABLES:
            stage = 'stage_' + table
            all_cols, writable = metadata[table]
            keys = SALDO_KEY if table == 'erp_cash_saldos' else ['fecha_periodo'] if table == 'erp_cash_periodos' else ['id'] if 'id' in all_cols else all_cols
            # JSON arrays support nulls and give PostgreSQL an equality hash join.
            join = sql.SQL('jsonb_build_array({}) = jsonb_build_array({})').format(fields(keys, 'p'), fields(keys, 's'))
            for relation in (table, stage):
                duplicate = prod.execute(sql.SQL('SELECT EXISTS (SELECT 1 FROM {} GROUP BY {} HAVING count(*)>1)').format(ident(relation), fields(keys))).fetchone()[0]
                if duplicate:
                    raise RuntimeError('Duplicate comparison keys: ' + relation)
            compare_p = sql.SQL("to_jsonb(p)-'id'") if table == 'erp_cash_saldos' else sql.SQL('to_jsonb(p)')
            compare_s = sql.SQL("to_jsonb(s)-'id'") if table == 'erp_cash_saldos' else sql.SQL('to_jsonb(s)')
            extra_query = sql.SQL("SELECT count(*),md5(COALESCE(string_agg(md5(to_jsonb(p)::text),'' ORDER BY to_jsonb(p)::text),'')) FROM {} p WHERE NOT EXISTS(SELECT 1 FROM {} s WHERE {})").format(ident(table), ident(stage), join)
            extras_before = prod.execute(extra_query).fetchone()
            updates = [c for c in writable if c != 'id' and c not in keys]
            updated = 0
            if updates:
                updated = prod.execute(sql.SQL('UPDATE {} p SET ({})=({}) FROM {} s WHERE {} AND {} IS DISTINCT FROM {}').format(ident(table), fields(updates), fields(updates, 's'), ident(stage), join, compare_p, compare_s)).rowcount
            if table == 'erp_cash_saldos':
                select = sql.SQL('(SELECT COALESCE(max(id),0) FROM {})+row_number() OVER(ORDER BY s.id),{}').format(ident(table), fields([c for c in writable if c != 'id'], 's'))
                insert_columns = ['id'] + [c for c in writable if c != 'id']
            else:
                select = fields(writable, 's')
                insert_columns = writable
            inserted = prod.execute(sql.SQL('INSERT INTO {} ({}) SELECT {} FROM {} s WHERE NOT EXISTS(SELECT 1 FROM {} p WHERE {})').format(ident(table), fields(insert_columns), select, ident(stage), ident(table), join)).rowcount
            mismatch = prod.execute(sql.SQL('SELECT count(*) FROM {} s WHERE NOT EXISTS(SELECT 1 FROM {} p WHERE {} AND {} IS NOT DISTINCT FROM {})').format(ident(stage), ident(table), join, compare_p, compare_s)).fetchone()[0]
            extras_after = prod.execute(extra_query).fetchone()
            if mismatch or extras_after != extras_before:
                raise RuntimeError('Verification failed: ' + table)
            after = prod.execute(sql.SQL('SELECT count(*) FROM {}').format(ident(table))).fetchone()[0]
            if 'id' in writable:
                seq = prod.execute("SELECT pg_get_serial_sequence(%s,'id')", (table,)).fetchone()[0]
                if seq:
                    prod.execute(sql.SQL('SELECT setval(%s,GREATEST((SELECT last_value FROM {}),(SELECT max(id) FROM {})),true)').format(sql.Identifier(*seq.split('.')), ident(table)), (seq,))
            report['tables'][table].update({'inserted': inserted, 'updated': updated, 'after': after, 'mismatches_with_test': mismatch, 'exclusive_production_preserved': extras_before[0]})
            print(json.dumps({table: {k: v for k,v in report['tables'][table].items() if k not in ('columns','writable_columns','backup_sha256')}}), flush=True)
        (folder / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    report['committed'] = True
    (folder / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('COMMITTED; REPORT=' + str(folder / 'report.json'), flush=True)


if __name__ == '__main__':
    main()
