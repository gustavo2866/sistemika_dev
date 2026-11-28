"""Read-only ERP data comparison, reporting counts without exporting row values."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
TABLES = ['erp_cuenta_tipos', 'erp_cuentas', 'erp_empresas', 'erp_indice',
          'erp_libro_diario', 'erp_libro_mayor', 'erp_rubros']
AUDIT = {'created_at', 'updated_at'}


def connect(filename):
    url = dotenv_values(ROOT / filename)['DATABASE_URL'].replace('postgresql+psycopg://', 'postgresql://')
    conn = psycopg.connect(url, connect_timeout=20)
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    conn.read_only = True
    conn.execute("SET LOCAL statement_timeout = '120s'")
    return conn


def hashes(conn, table):
    rows = conn.execute(sql.SQL('SELECT id, md5(to_jsonb(t)::text) FROM public.{} t').format(sql.Identifier(table))).fetchall()
    return dict(rows)


def values(conn, table, ids):
    return dict(conn.execute(sql.SQL('SELECT id, to_jsonb(t) FROM public.{} t WHERE id = ANY(%s)').format(sql.Identifier(table)), (ids,)).fetchall())


def main():
    report = {'timestamp_utc': datetime.now(UTC).isoformat(), 'comparison_key': 'id', 'tables': {}}
    with connect('.env') as test, connect('.env.production.local') as prod, ThreadPoolExecutor(max_workers=2) as pool:
        for table in TABLES:
            ft = pool.submit(hashes, test, table)
            fp = pool.submit(hashes, prod, table)
            ht, hp = ft.result(), fp.result()
            kt, kp = set(ht), set(hp)
            common = kt & kp
            changed = sorted(k for k in common if ht[k] != hp[k])
            columns = Counter()
            business = 0
            for offset in range(0, len(changed), 2000):
                ids = changed[offset:offset+2000]
                ft = pool.submit(values, test, table, ids)
                fp = pool.submit(values, prod, table, ids)
                vt, vp = ft.result(), fp.result()
                for key in ids:
                    diffs = {c for c in vt[key].keys() | vp[key].keys() if vt[key].get(c) != vp[key].get(c)}
                    columns.update(diffs)
                    business += bool(diffs - AUDIT)
            item = {'test_rows': len(ht), 'production_rows': len(hp), 'only_test': len(kt-kp),
                    'only_production': len(kp-kt), 'common_ids': len(common), 'identical_rows': len(common)-len(changed),
                    'different_rows': len(changed), 'different_excluding_created_updated': business,
                    'different_columns': dict(columns.most_common())}
            report['tables'][table] = item
            print(json.dumps({table: item}), flush=True)
    target = ROOT / 'tmp' / ('erp_data_comparison_' + datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ') + '.json')
    target.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('REPORT=' + str(target), flush=True)


if __name__ == '__main__':
    main()
