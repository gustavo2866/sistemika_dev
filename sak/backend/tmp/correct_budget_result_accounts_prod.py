"""Limpieza autorizada de reales de cuentas ajenas a Resultado. Conserva plan e IDs."""
import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]
AFFECTED="""p.deleted_at IS NULL AND (c.deleted_at IS NOT NULL OR c.tipo IS DISTINCT FROM 'Resultado')
    AND (p.real_ingreso<>0 OR p.real_egreso<>0)"""

def dump(path,value):
    path.write_text(json.dumps(value,default=str,ensure_ascii=False,indent=2),encoding='utf-8')

def plan_hash(conn):
    digest=hashlib.sha256()
    for row in conn.execute("""SELECT (to_jsonb(p)-ARRAY['real_ingreso','real_egreso','updated_at','version'])::text value
        FROM public.erp_presupuestos p ORDER BY id"""):
        digest.update(row['value'].encode('utf-8'))
    return digest.hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    folder=ROOT/'tmp'/('correccion_presupuesto_resultado_'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir()
    path=folder/'resultado.json'
    report={'fecha_utc':datetime.now(UTC).isoformat(),'aplicar':args.apply,'estado':'PREPARANDO'}
    dump(path,report)
    url=dotenv_values(ROOT/'.env.production.local')['DATABASE_URL'].replace('postgresql+psycopg://','postgresql://')
    try:
        with psycopg.connect(url,connect_timeout=15,row_factory=dict_row) as conn:
            conn.execute("SET LOCAL lock_timeout='15s'")
            conn.execute("SET LOCAL statement_timeout='90s'")
            conn.execute('SELECT pg_advisory_xact_lock(821670431)')
            active=conn.execute("SELECT id,estado FROM erp_sincronizaciones WHERE estado IN ('PENDIENTE','EJECUTANDO','ERROR') FOR UPDATE").fetchall()
            if active:
                raise RuntimeError(f'Sincronizacion activa: {active}')
            conn.execute('LOCK TABLE public.erp_presupuestos IN SHARE ROW EXCLUSIVE MODE')
            conn.execute('LOCK TABLE public.erp_cuentas IN SHARE MODE')
            before=plan_hash(conn)
            rows=conn.execute(f'''SELECT p.*,c.tipo,c.nro_cuenta,c.cod_cuenta,c.descripcion cuenta_descripcion
                FROM public.erp_presupuestos p JOIN public.erp_cuentas c ON c.id=p.erp_cuenta_id
                WHERE {AFFECTED} ORDER BY p.fecha,p.proyecto_id,p.id''').fetchall()
            backup=folder/'presupuestos_antes.json'
            dump(backup,rows)
            report['respaldo']={'archivo':backup.name,'filas':len(rows),'sha256':hashlib.sha256(backup.read_bytes()).hexdigest()}
            report['por_anio_tipo']=conn.execute(f'''SELECT extract(year from p.fecha)::int anio,c.tipo,
                count(*) registros,sum(p.real_ingreso) ingreso_a_limpiar,sum(p.real_egreso) egreso_a_limpiar
                FROM public.erp_presupuestos p JOIN public.erp_cuentas c ON c.id=p.erp_cuenta_id
                WHERE {AFFECTED} GROUP BY 1,2 ORDER BY 1,2''').fetchall()
            ids=[row['id'] for row in rows]
            updated=conn.execute('''UPDATE public.erp_presupuestos SET real_ingreso=0,real_egreso=0,
                updated_at=timezone('UTC',now()),version=version+1 WHERE id=ANY(%s)''',(ids,)).rowcount
            remaining=conn.execute(f'''SELECT count(*) n FROM public.erp_presupuestos p
                JOIN public.erp_cuentas c ON c.id=p.erp_cuenta_id WHERE {AFFECTED}''').fetchone()['n']
            if updated!=len(rows) or remaining or plan_hash(conn)!=before:
                raise RuntimeError('Fallo de conciliacion o cambios en planificados/IDs/personal')
            report.update(filas_corregidas=updated,reales_ajenos_a_resultado_restantes=remaining,
                planificados_ids_personal_conservados=True)
            report['divisadero_noviembre']=conn.execute('''SELECT p.proyecto_id,pr.nombre,
                sum(p.real_ingreso) real_ingreso,sum(p.real_egreso) real_egreso,
                sum(p.real_ingreso-p.real_egreso) resultado
                FROM public.erp_presupuestos p JOIN proyectos pr ON pr.id=p.proyecto_id
                WHERE p.deleted_at IS NULL AND pr.centro_costo=1212 AND p.fecha>='2026-11-01' AND p.fecha<'2026-12-01'
                GROUP BY 1,2''').fetchall()
            balance=conn.execute('''SELECT -sum(m.total_debe+m.total_haber) resultado
                FROM erp_libro_mayor m JOIN erp_cuentas c ON c.nro_cuenta=m.cuenta_codigo AND c.deleted_at IS NULL
                WHERE m.deleted_at IS NULL AND m.periodo_anio=2026 AND m.periodo_mes=11 AND m.nivel='subcuenta'
                AND m.empresa_id IN(1,2,5) AND trim(m.centro_costo)='1212' AND c.tipo='Resultado' ''').fetchone()
            report['balance_resultado_centro_1212']=balance
            if sum(row['resultado'] for row in report['divisadero_noviembre'])!=balance['resultado']:
                raise RuntimeError('Divisadero no concilia con el resultado completo del Mayor')
            report['estado']='VERIFICADO_ANTES_DE_COMMIT'
            dump(path,report)
            if args.apply:
                conn.commit()
                report['estado']='CONFIRMADO'
            else:
                conn.rollback()
                report['estado']='SIMULACION_REVERTIDA'
        dump(path,report)
        print(json.dumps({'informe':str(path),**report},default=str),flush=True)
    except Exception as exc:
        report.update(estado='ERROR_REVISAR',error=str(exc))
        dump(path,report)
        raise

if __name__=='__main__':
    main()
