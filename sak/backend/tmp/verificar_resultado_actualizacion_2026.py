import json
from pathlib import Path
import sys

from dotenv import load_dotenv
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv('.env', override=True)
from app.db import engine

report = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else 'tmp/actualizacion_erp_verificada_2026.json').read_text(encoding='utf-8'))
companies = [item for month in report['meses'] for item in month['empresas'].values()]
summary = {
    'estado': report['estado'], 'ejecuciones': report['ejecuciones'],
    'meses': len(report['meses']), 'comparaciones': len(companies),
    'movimientos': sum(item['diario'] for item in companies),
    'filas_mayor': sum(item['mayor'] for item in companies),
    'grupos_con_diferencias': sum(len(item['comparacion']['diferencias']) for item in companies),
    'grupos_solo_cero': sum(item['comparacion']['grupos_solo_cero'] for item in companies),
    'advertencias': sum(item['advertencias'] for item in companies),
}
queries = {
    'historico_diario': 'SELECT count(*) FROM public.erp_libro_diario WHERE periodo_anio BETWEEN 2024 AND 2025',
    'historico_mayor': 'SELECT count(*) FROM public.erp_libro_mayor WHERE periodo_anio BETWEEN 2024 AND 2025',
    'diario_2026': 'SELECT empresa_id,count(*) AS filas FROM public.erp_libro_diario WHERE periodo_anio=2026 AND periodo_mes BETWEEN 1 AND 11 AND deleted_at IS NULL GROUP BY empresa_id ORDER BY empresa_id',
    'mayor_2026': 'SELECT empresa_id,count(*) AS filas FROM public.erp_libro_mayor WHERE periodo_anio=2026 AND periodo_mes BETWEEN 1 AND 11 AND deleted_at IS NULL GROUP BY empresa_id ORDER BY empresa_id',
    'marcadores': 'SELECT mayor_vigente,count(*) AS meses FROM public.erp_actualizaciones_periodos WHERE fecha_periodo BETWEEN DATE \'2026-01-01\' AND DATE \'2026-11-01\' GROUP BY mayor_vigente',
    'periodos_cash': 'SELECT fecha_periodo,estado FROM public.erp_cash_periodos WHERE fecha_periodo BETWEEN DATE \'2026-01-01\' AND DATE \'2026-11-01\' AND deleted_at IS NULL ORDER BY fecha_periodo',
}
with engine.connect() as conn:
    for label, query in queries.items():
        summary[label] = [dict(row) for row in conn.execute(text(query)).mappings()]
    ids = ','.join(str(int(value)) for value in report['ejecuciones'].values())
    summary['ejecuciones_db'] = [dict(row) for row in conn.execute(text('SELECT id,empresa_id,estado FROM public.erp_actualizaciones WHERE id IN ('+ids+') ORDER BY empresa_id')).mappings()]
print(json.dumps(summary, default=str, ensure_ascii=True, indent=2))
