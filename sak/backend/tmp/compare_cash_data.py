"""Compare CASH data using ERP source identifiers where appropriate; read only."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from compare_erp_data import connect, ROOT

TABLES = ['erp_cash_cuenta_referencias', 'erp_cash_cuentas', 'erp_cash_diarios',
          'erp_cash_map', 'erp_cash_pendientes_input', 'erp_cash_periodos',
          'erp_cash_proyectado', 'erp_cash_saldos', 'erp_cash_subctas']


def snapshot(filename):
    output = {}
    with connect(filename) as conn:
        for table in TABLES:
            pk = [r[0] for r in conn.execute("SELECT a.attname FROM pg_index i CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(attnum,pos) JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.attnum WHERE i.indrelid=%s::regclass AND i.indisprimary ORDER BY k.pos", (table,))]
            keys = ['source_id'] if table in ('erp_cash_diarios', 'erp_cash_saldos') else ['fecha_periodo'] if table == 'erp_cash_periodos' else pk
            rows = [r[0] for r in conn.execute('SELECT to_jsonb(t) FROM public.' + table + ' t')]
            mapping = {tuple(row[k] for k in keys): row for row in rows}
            if len(mapping) != len(rows):
                raise ValueError('Non-unique keys: ' + table)
            output[table] = (keys, mapping)
    return output


def main():
    with ThreadPoolExecutor(max_workers=2) as pool:
        ft = pool.submit(snapshot, '.env')
        fp = pool.submit(snapshot, '.env.production.local')
        test, prod = ft.result(), fp.result()
    report = {'timestamp_utc': datetime.now(UTC).isoformat(), 'tables': {}}
    for table in TABLES:
        keys, t = test[table]
        _, p = prod[table]
        common = t.keys() & p.keys()
        cols = Counter()
        count = business = 0
        details = []
        for key in sorted(common):
            differences = {c for c in t[key].keys() | p[key].keys() if t[key].get(c) != p[key].get(c)}
            count += bool(differences)
            business += bool(differences - {'id', 'created_at', 'updated_at'})
            cols.update(differences)
            if table == 'erp_cash_periodos' and differences:
                details.append({'period': key[0], 'fields': {c: {'test': t[key].get(c), 'production': p[key].get(c)} for c in sorted(differences - {'id', 'created_at', 'updated_at'})}})
        item = {'key': keys, 'test': len(t), 'production': len(p), 'common': len(common),
                'only_test': len(t.keys()-p.keys()), 'only_production': len(p.keys()-t.keys()),
                'different_rows': count, 'different_excluding_id_created_updated': business,
                'different_columns': dict(cols.most_common())}
        if details:
            item['period_details'] = details
        report['tables'][table] = item
        print(json.dumps({table: item}), flush=True)
    path = ROOT / 'tmp' / ('cash_data_comparison_' + datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ') + '.json')
    path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print('REPORT=' + str(path))


if __name__ == '__main__':
    main()
