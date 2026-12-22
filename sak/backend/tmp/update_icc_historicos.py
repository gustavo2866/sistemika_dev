"""Ajuste ICC puntual 2024-2025 en produccion, empresas 1,2,5."""
import argparse
import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
SCOPE = 't.deleted_at IS NULL AND t.empresa_id IN (1,2,5) AND t.periodo_anio IN (2024,2025)'
NOMINAL = "md5((to_jsonb(t)-ARRAY['total_debe_actualizado','total_haber_actualizado','updated_at','version'])::text)"

def dump(path, data):
    path.write_text(json.dumps(data,default=str,ensure_ascii=False,indent=2),encoding='utf-8')

def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    folder=ROOT/'tmp'/('icc_historicos_'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir()
    report={'fecha_utc':datetime.now(UTC).isoformat(),'aplicar':args.apply,'estado':'INICIANDO',
            'anios':[2024,2025],'empresas':[1,2,5],'destino_solicitado':'2026-12'}
    path=folder/'resultado.json'
    dump(path,report)
    config=dotenv_values(ROOT/'.env.production.local')
    url=config['DATABASE_URL'].replace('postgresql+psycopg://','postgresql://')
    try:
        with psycopg.connect(url,connect_timeout=15,row_factory=dict_row) as conn:
            conn.execute("SET LOCAL lock_timeout='15s'")
            conn.execute("SET LOCAL statement_timeout='120s'")
            conn.execute('SELECT pg_advisory_xact_lock(821670431)')
            active=conn.execute("SELECT id,estado FROM public.erp_sincronizaciones WHERE estado IN ('PENDIENTE','EJECUTANDO','ERROR') FOR UPDATE").fetchall()
            if active:
                raise RuntimeError(f'Sincronizacion activa o pendiente: {active}')
            conn.execute('LOCK TABLE public.erp_libro_mayor IN SHARE ROW EXCLUSIVE MODE')
            conn.execute('LOCK TABLE public.erp_indice IN SHARE MODE')
            rows=conn.execute("SELECT id,fecha,valor FROM public.erp_indice WHERE codigo='ICC' AND deleted_at IS NULL ORDER BY fecha,id").fetchall()
            indices={r['fecha'].replace(day=1):Decimal(r['valor']) for r in rows}
            def resolve(period):
                candidates=[p for p in indices if p<=period]
                if not candidates:
                    raise RuntimeError(f'Falta ICC para {period}')
                selected=max(candidates)
                if indices[selected]<=0:
                    raise RuntimeError(f'ICC no positivo: {selected}')
                return selected
            target=resolve(date(2026,12,1))
            periods=conn.execute(f'SELECT DISTINCT periodo_anio,periodo_mes FROM public.erp_libro_mayor t WHERE {SCOPE} ORDER BY 1,2').fetchall()
            conn.execute('CREATE TEMP TABLE factores(anio int,mes int,factor numeric,PRIMARY KEY(anio,mes)) ON COMMIT DROP')
            factors=[]
            for row in periods:
                period=date(row['periodo_anio'],row['periodo_mes'],1)
                origin=resolve(period)
                factor=indices[target]/indices[origin]
                conn.execute('INSERT INTO factores VALUES(%s,%s,%s)',(period.year,period.month,factor))
                factors.append({'periodo':str(period),'origen':str(origin),'factor':factor})
            if len(periods)!=24:
                raise RuntimeError(f'Se esperaban 24 meses, hay {len(periods)}')
            conn.execute(f'''CREATE TEMP TABLE esperado ON COMMIT DROP AS
                SELECT t.id,t.periodo_anio,t.es_obra,t.total_debe_actualizado antes_debe,
                    t.total_haber_actualizado antes_haber,t.updated_at antes_updated_at,t.version antes_version,
                    cast(t.total_debe*f.factor AS numeric(18,6)) debe,
                    cast(t.total_haber*f.factor AS numeric(18,6)) haber,
                    {NOMINAL} nominal_hash
                FROM public.erp_libro_mayor t JOIN factores f ON f.anio=t.periodo_anio AND f.mes=t.periodo_mes
                WHERE {SCOPE}''')
            conn.execute('CREATE UNIQUE INDEX ON esperado(id)')
            report.update(destino_efectivo=str(target),icc_destino=indices[target],factores=factors)
            report['antes']=conn.execute('''SELECT periodo_anio anio,count(*) registros,
                count(*) FILTER(WHERE es_obra) obras,
                count(*) FILTER(WHERE antes_debe IS NULL OR antes_haber IS NULL) sin_ajuste,
                count(*) FILTER(WHERE antes_debe IS DISTINCT FROM debe OR antes_haber IS DISTINCT FROM haber) por_actualizar
                FROM esperado GROUP BY 1 ORDER BY 1''').fetchall()
            backup=folder/'mayor_icc_antes.csv'
            with backup.open('wb') as output, conn.cursor() as cur:
                with cur.copy('''COPY (SELECT id,antes_debe,antes_haber,antes_updated_at,antes_version
                    FROM esperado WHERE antes_debe IS DISTINCT FROM debe OR antes_haber IS DISTINCT FROM haber
                    ORDER BY id) TO STDOUT WITH (FORMAT CSV,HEADER TRUE)''') as stream:
                    for block in stream:
                        output.write(block)
            report['respaldo']={'archivo':backup.name,'sha256':hashlib.sha256(backup.read_bytes()).hexdigest()}
            dump(path,report)
            updated=conn.execute('''UPDATE public.erp_libro_mayor t SET total_debe_actualizado=e.debe,
                total_haber_actualizado=e.haber,updated_at=timezone('UTC',now()),version=t.version+1
                FROM esperado e WHERE t.id=e.id AND (t.total_debe_actualizado IS DISTINCT FROM e.debe
                OR t.total_haber_actualizado IS DISTINCT FROM e.haber)''').rowcount
            verification=conn.execute(f'''SELECT count(*) registros,
                count(*) FILTER(WHERE t.total_debe_actualizado IS DISTINCT FROM e.debe
                    OR t.total_haber_actualizado IS DISTINCT FROM e.haber) diferencias_icc,
                count(*) FILTER(WHERE {NOMINAL} IS DISTINCT FROM e.nominal_hash) diferencias_nominales
                FROM public.erp_libro_mayor t JOIN esperado e ON e.id=t.id''').fetchone()
            if verification['diferencias_icc'] or verification['diferencias_nominales']:
                raise RuntimeError(f'Conciliacion fallida: {verification}')
            if updated!=sum(r['por_actualizar'] for r in report['antes']):
                raise RuntimeError('Cantidad actualizada no coincide con el respaldo')
            report.update(filas_actualizadas=updated,verificacion=verification,estado='VERIFICADO_ANTES_DE_COMMIT')
            dump(path,report)
            if args.apply:
                conn.commit()
                report['estado']='CONFIRMADO'
                with psycopg.connect(url,connect_timeout=15,row_factory=dict_row,options='-c default_transaction_read_only=on') as check:
                    verified=check.execute(f'''SELECT t.periodo_anio anio,count(*) registros,
                        count(*) FILTER(WHERE t.total_debe_actualizado IS NULL OR t.total_haber_actualizado IS NULL) sin_ajuste
                        FROM public.erp_libro_mayor t WHERE {SCOPE} GROUP BY 1 ORDER BY 1''').fetchall()
                    report['lectura_posterior']=verified
                    if any(r['sin_ajuste'] for r in verified):
                        raise RuntimeError('Hay valores nulos luego de confirmar')
            else:
                conn.rollback()
                report['estado']='SIMULACION_REVERTIDA'
        dump(path,report)
        print(json.dumps({'informe':str(path),**{k:v for k,v in report.items() if k!='factores'}},default=str),flush=True)
    except Exception as exc:
        report.update(estado='ERROR_REVISAR',error=str(exc))
        dump(path,report)
        raise

if __name__=='__main__':
    run()
