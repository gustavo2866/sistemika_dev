"""Auditoria final de solo lectura, con la equivalencia aprobada de subcuentas."""
import json
import sys
from decimal import localcontext
from pathlib import Path

from dotenv import load_dotenv
import psycopg
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv('.env', override=True)
from app.db import engine
from app.models.erp.libro_diario_sync import get_source_connection_kwargs
from scripts.ejecutar_actualizacion_erp_verificada import AMOUNTS, comparison

first = json.loads(Path('tmp/actualizacion_erp_verificada_2026.json').read_text(encoding='utf-8'))
last = json.loads(Path('tmp/actualizacion_erp_verificada_2026_continuacion.json').read_text(encoding='utf-8'))
assert last['estado'] == 'COMPLETA', last.get('error')
report = {
    'estado': 'COMPLETA', 'desde': first['desde'], 'hasta': last['hasta'],
    'ejecuciones': last['ejecuciones'], 'ejecuciones_enero_julio': first['ejecuciones'],
    'regla_subcuenta': '0 equivale a vacio solo al agrupar Mayor; Diario conserva original',
    'meses': [m for m in first['meses'] if m['periodo'] < '2026-08'] + last['meses'],
}
query = 'SELECT cuenta_codigo,tipo_subcuenta,nro_subcuenta,centro_costo,' + ','.join(AMOUNTS)
with psycopg.connect(**get_source_connection_kwargs(), connect_timeout=20) as origin, engine.connect() as local:
    origin.read_only = True
    origin.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
    for month in report['meses']:
        year, number = map(int, month['periodo'].split('-'))
        for company, item in month['empresas'].items():
            source = origin.execute(query + " FROM public.libro_mayor WHERE empresa_id=%s AND periodo_anio=%s AND periodo_mes=%s AND nivel='subcuenta'", (int(company), year, number)).fetchall()
            rows = local.execute(text(query + " FROM public.erp_libro_mayor WHERE empresa_id=:empresa AND periodo_anio=:anio AND periodo_mes=:mes AND nivel='subcuenta' AND deleted_at IS NULL"), {'empresa':int(company),'anio':year,'mes':number}).all()
            with localcontext() as ctx:
                ctx.prec = 80
                item['comparacion'] = comparison(rows, source)
        print(month['periodo'], 'diferencias', sum(len(i['comparacion']['diferencias']) for i in month['empresas'].values()), flush=True)
if any(i['comparacion']['diferencias'] for m in report['meses'] for i in m['empresas'].values()):
    report['estado'] = 'ERROR'
Path('tmp/actualizacion_erp_verificada_2026_final.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
assert report['estado'] == 'COMPLETA'
