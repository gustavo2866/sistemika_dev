"""Comparacion de solo lectura: produccion local vs ERP, noviembre 2026."""
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
AMOUNTS = ('saldo_anterior', 'total_debe', 'total_haber', 'saldo_periodo', 'saldo_acumulado')
KEYS = ('empresa_id', 'cuenta_codigo', 'tipo_subcuenta', 'nro_subcuenta', 'centro_costo')
ZERO = Decimal(0)
prod = dotenv_values(ROOT / '.env.production.local')
source = dotenv_values(ROOT / '.env')
prod_url = prod['DATABASE_URL'].replace('postgresql+psycopg://', 'postgresql://')
source_kwargs = dict(host=source['ERP_SOURCE_DB_HOST'], dbname=source['ERP_SOURCE_DB_NAME'],
    user=source['ERP_SOURCE_DB_USER'], password=source.get('NEON_DB_PASSWORD') or source.get('ERP_SOURCE_DB_PASSWORD'))


def read(origin):
    kwargs = {'conninfo': prod_url} if origin == 'produccion' else source_kwargs
    table = 'erp_libro_mayor' if origin == 'produccion' else 'libro_mayor'
    where = "periodo_anio=2026 AND periodo_mes=11" + (' AND deleted_at IS NULL' if origin == 'produccion' else '')
    with psycopg.connect(**kwargs, connect_timeout=15, row_factory=dict_row) as c:
        c.read_only = True
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        c.execute("SET LOCAL statement_timeout = '60s'")
        summary = c.execute(f'''SELECT empresa_id,nivel,count(*) registros,
            {','.join(f'coalesce(sum({a}),0) AS {a}' for a in AMOUNTS)},
            min(recalculado_en) recalculado_desde,max(recalculado_en) recalculado_hasta
            FROM public.{table} WHERE {where} GROUP BY empresa_id,nivel ORDER BY empresa_id,nivel''').fetchall()
        rows = c.execute(f'''SELECT {','.join(KEYS+AMOUNTS)} FROM public.{table}
            WHERE {where} AND nivel='subcuenta' ''').fetchall()
        names = {} if origin == 'produccion' else {r['nro_cta']:r['nombre'] for r in c.execute(
            'SELECT nro_cta,nombre FROM public.dim_cuenta').fetchall()}
        return summary, rows, names


def normalized_key(row):
    values = [row['empresa_id'], row['cuenta_codigo']]
    for name in KEYS[2:]:
        value = str(row[name]).strip() if row[name] is not None else ''
        values.append(None if not value or (name == 'nro_subcuenta' and value == '0') else value)
    return tuple(values)


def grouped(rows, companies):
    result = {}
    counts = defaultdict(int)
    for row in rows:
        if row['empresa_id'] not in companies:
            continue
        key = normalized_key(row)
        counts[key] += 1
        target = result.setdefault(key, dict.fromkeys(AMOUNTS, ZERO))
        for amount in AMOUNTS:
            target[amount] += row[amount] or ZERO
    return result, counts


def main():
    with ThreadPoolExecutor(max_workers=2) as pool:
        local_future = pool.submit(read, 'produccion')
        erp_future = pool.submit(read, 'erp')
        local_summary, local_rows, _ = local_future.result()
        erp_summary, erp_rows, names = erp_future.result()
    companies = sorted({1, 2, 5} | {r['empresa_id'] for r in local_rows})
    local, lc = grouped(local_rows, companies)
    erp, ec = grouped(erp_rows, companies)
    differences = []
    company_stats = []
    for key in sorted(local.keys() | erp.keys(), key=str):
        lv, ev = local.get(key), erp.get(key)
        deltas = {a:(lv or {}).get(a, ZERO)-(ev or {}).get(a, ZERO) for a in AMOUNTS}
        if lv is None or ev is None or any(abs(v) > Decimal('0.005') for v in deltas.values()):
            differences.append({**dict(zip(KEYS, key)), 'descripcion':names.get(key[1]),
                'estado':'solo_erp' if lv is None else 'solo_produccion' if ev is None else 'importes_distintos',
                'produccion':lv, 'erp':ev, 'diferencia_produccion_menos_erp':deltas})
    for company in companies:
        entry = {'empresa_id':company, 'claves_produccion':sum(k[0]==company for k in local),
            'claves_erp':sum(k[0]==company for k in erp),
            'diferencias':sum(r['empresa_id']==company for r in differences)}
        for name, data in [('produccion',local),('erp',erp)]:
            entry[name] = {a:sum((v[a] for k,v in data.items() if k[0]==company),ZERO) for a in AMOUNTS}
        company_stats.append(entry)
    report = {'fecha_consulta_utc':datetime.now(UTC).isoformat(),'periodo':'2026-11',
        'alcance':'Mayor nivel subcuenta; claves de negocio; nro_subcuenta 0 y vacio equivalentes',
        'empresas_comparadas':companies, 'resumen_por_empresa':company_stats,
        'resumen_produccion_por_nivel':local_summary, 'resumen_erp_por_nivel':erp_summary,
        'diferencias':differences,
        'claves_repetidas_produccion':sum(v>1 for v in lc.values()),
        'claves_repetidas_erp':sum(v>1 for v in ec.values())}
    path = ROOT/'tmp'/f'comparacion_mayor_produccion_erp_202611_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json'
    path.write_text(json.dumps(report,ensure_ascii=False,default=str,indent=2),encoding='utf-8')
    print(json.dumps({'reporte':str(path),'resumen_por_empresa':company_stats,
        'tipos_diferencia':{state:sum(r['estado']==state for r in differences) for state in
            ['solo_erp','solo_produccion','importes_distintos']},
        'repetidas_produccion':report['claves_repetidas_produccion'],
        'repetidas_erp':report['claves_repetidas_erp'],
        'mayores_diferencias':sorted(differences,key=lambda r:abs(r['diferencia_produccion_menos_erp']['saldo_acumulado']),reverse=True)[:10]},
        ensure_ascii=True,default=str),flush=True)


if __name__ == '__main__':
    main()
