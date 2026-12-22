"""Auditoria de solo lectura: ICC, Mayor y reales de presupuesto 2026."""
import json
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.services.erp_actualizacion_csv import STRIP_CHARACTERS

def main():
    config=dotenv_values(ROOT/'.env.production.local')
    url=config['DATABASE_URL'].replace('postgresql+psycopg://','postgresql://')
    report={'fecha_utc':datetime.now(UTC).isoformat(),'solo_lectura':True,'anio':2026,'empresas':[1,2,5]}
    with psycopg.connect(url,connect_timeout=15,row_factory=dict_row,options='-c default_transaction_read_only=on') as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        conn.execute("SET LOCAL statement_timeout='120s'")
        indices={r['fecha'].replace(day=1):Decimal(r['valor']) for r in conn.execute("SELECT fecha,valor FROM public.erp_indice WHERE codigo='ICC' AND deleted_at IS NULL ORDER BY fecha,id")}
        def resolve(period):
            selected=max(p for p in indices if p<=period)
            if indices[selected]<=0:
                raise RuntimeError(f'ICC invalido: {selected}')
            return selected
        target=resolve(date(2026,12,1))
        report.update(icc_destino_periodo=target,icc_destino_valor=indices[target])
        factors=[]
        params=[]
        for month in range(1,13):
            origin=resolve(date(2026,month,1))
            factor=indices[target]/indices[origin]
            factors.append({'mes':month,'icc_origen_periodo':origin,'icc_origen':indices[origin],'factor':factor})
            params.extend((month,factor))
        report['factores']=factors
        cte='WITH factores(mes,factor) AS (VALUES '+','.join(['(%s::int,%s::numeric)']*12)+'''), calculo AS (
            SELECT t.*,cast(t.total_debe*f.factor AS numeric(18,6)) esperado_debe,
            cast(t.total_haber*f.factor AS numeric(18,6)) esperado_haber
            FROM public.erp_libro_mayor t JOIN factores f ON f.mes=t.periodo_mes
            WHERE t.deleted_at IS NULL AND t.periodo_anio=2026 AND t.empresa_id IN (1,2,5)) '''
        report['icc_por_mes_empresa']=conn.execute(cte+'''SELECT periodo_mes,empresa_id,count(*) registros,
            count(*) FILTER(WHERE es_obra) obras,
            count(*) FILTER(WHERE total_debe_actualizado IS NULL OR total_haber_actualizado IS NULL) sin_ajuste,
            count(*) FILTER(WHERE total_debe_actualizado IS DISTINCT FROM esperado_debe OR total_haber_actualizado IS DISTINCT FROM esperado_haber) diferencias,
            count(*) FILTER(WHERE es_obra AND (total_debe_actualizado IS DISTINCT FROM esperado_debe OR total_haber_actualizado IS DISTINCT FROM esperado_haber)) diferencias_obra,
            max(abs(total_debe_actualizado-esperado_debe)) max_diferencia_debe,
            max(abs(total_haber_actualizado-esperado_haber)) max_diferencia_haber
            FROM calculo GROUP BY 1,2 ORDER BY 1,2''',params).fetchall()
        report['muestra_diferencias_icc']=conn.execute(cte+'''SELECT id,empresa_id,periodo_mes,cuenta_codigo,es_obra,
            total_debe,total_haber,total_debe_actualizado,total_haber_actualizado,esperado_debe,esperado_haber
            FROM calculo WHERE total_debe_actualizado IS DISTINCT FROM esperado_debe OR total_haber_actualizado IS DISTINCT FROM esperado_haber
            ORDER BY greatest(abs(coalesce(total_debe_actualizado,0)-esperado_debe),abs(coalesce(total_haber_actualizado,0)-esperado_haber)) DESC LIMIT 15''',params).fetchall()
        report['identidades_mayor']=conn.execute('''SELECT empresa_id,count(*) registros,
            count(*) FILTER(WHERE abs(saldo_periodo-(total_debe+total_haber))>0.005) diferencias_movimiento,
            count(*) FILTER(WHERE abs(saldo_acumulado-(saldo_anterior+saldo_periodo))>0.005) diferencias_acumulado
            FROM public.erp_libro_mayor WHERE deleted_at IS NULL AND periodo_anio=2026 AND empresa_id IN (1,2,5)
            GROUP BY 1 ORDER BY 1''').fetchall()
        report['diario_vs_mayor']=conn.execute('''WITH d AS (
            SELECT empresa_id,periodo_mes,cuenta_codigo,sum(debe) debe,sum(haber) haber
            FROM public.erp_libro_diario WHERE deleted_at IS NULL AND periodo_anio=2026 AND empresa_id IN(1,2,5) GROUP BY 1,2,3),m AS (
            SELECT empresa_id,periodo_mes,cuenta_codigo,sum(total_debe) debe,sum(total_haber) haber
            FROM public.erp_libro_mayor WHERE deleted_at IS NULL AND periodo_anio=2026 AND empresa_id IN(1,2,5)
            AND nivel='subcuenta' GROUP BY 1,2,3)
            SELECT coalesce(d.empresa_id,m.empresa_id) empresa_id,coalesce(d.periodo_mes,m.periodo_mes) mes,
                count(*) cuentas,count(*) FILTER(WHERE abs(coalesce(d.debe,0)-coalesce(m.debe,0))>0.005 OR abs(coalesce(d.haber,0)-coalesce(m.haber,0))>0.005) diferencias
            FROM d FULL JOIN m USING(empresa_id,periodo_mes,cuenta_codigo) GROUP BY 1,2 ORDER BY 2,1''').fetchall()
        budget_cte='''WITH esperado AS (
            SELECT ld.periodo_mes mes,p.id proyecto_id,c.id erp_cuenta_id,
                sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos' THEN -(ld.debe+ld.haber) ELSE 0 END) ingreso,
                sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos' THEN 0 ELSE ld.debe+ld.haber END) egreso
            FROM public.erp_libro_diario ld JOIN public.proyectos p ON p.deleted_at IS NULL AND p.centro_costo<>0
                AND p.centro_costo::text=btrim(ld.centro_costo,%s)
            JOIN public.erp_cuentas c ON c.deleted_at IS NULL AND c.nro_cuenta=ld.cuenta_codigo
            LEFT JOIN public.erp_rubros r ON r.id=c.rubro_id
            WHERE ld.deleted_at IS NULL AND ld.periodo_anio=2026 AND ld.empresa_id IN(1,2,5) AND ld.es_obra
            GROUP BY 1,2,3),actual AS (
            SELECT extract(month from p.fecha)::int mes,p.proyecto_id,p.erp_cuenta_id,p.real_ingreso,p.real_egreso,
                lower(trim(coalesce(r.nombre,'')))='ingresos' es_ingreso
            FROM public.erp_presupuestos p JOIN public.erp_cuentas c ON c.id=p.erp_cuenta_id
            LEFT JOIN public.erp_rubros r ON r.id=c.rubro_id
            WHERE p.deleted_at IS NULL AND p.fecha>='2026-01-01' AND p.fecha<'2027-01-01'),comparado AS (
            SELECT coalesce(e.mes,a.mes) mes,coalesce(e.proyecto_id,a.proyecto_id) proyecto_id,
                coalesce(e.erp_cuenta_id,a.erp_cuenta_id) cuenta_id,
                coalesce(e.egreso,0) esperado_egreso,coalesce(a.real_egreso,0) real_egreso,
                coalesce(e.ingreso,0) esperado_ingreso,coalesce(a.real_ingreso,0) real_ingreso,a.es_ingreso,
                abs(coalesce(e.egreso,0)-coalesce(a.real_egreso,0))>0.005 OR
                    ((coalesce(a.es_ingreso,false) OR a.proyecto_id IS NULL) AND abs(coalesce(e.ingreso,0)-coalesce(a.real_ingreso,0))>0.005) diferencia
            FROM esperado e FULL JOIN actual a USING(mes,proyecto_id,erp_cuenta_id)) '''
        report['presupuesto_vs_diario']=conn.execute(budget_cte+'''SELECT mes,count(*) combinaciones,
            count(*) FILTER(WHERE diferencia) diferencias FROM comparado GROUP BY 1 ORDER BY 1''',(STRIP_CHARACTERS,)).fetchall()
        report['muestra_diferencias_presupuesto']=conn.execute(budget_cte+'''SELECT * FROM comparado WHERE diferencia
            ORDER BY abs(esperado_egreso-real_egreso)+abs(esperado_ingreso-real_ingreso) DESC LIMIT 15''',(STRIP_CHARACTERS,)).fetchall()
        report['clasificacion']=conn.execute('''SELECT periodo_mes,empresa_id,count(*) filas,
            count(*) FILTER(WHERE es_obra IS DISTINCT FROM EXISTS(SELECT 1 FROM proyectos p WHERE p.deleted_at IS NULL
                AND p.centro_costo<>0 AND p.centro_costo::text=btrim(t.centro_costo,%s))) diferencias
            FROM erp_libro_diario t WHERE deleted_at IS NULL AND periodo_anio=2026 AND empresa_id IN(1,2,5)
            GROUP BY 1,2 ORDER BY 1,2''',(STRIP_CHARACTERS,)).fetchall()
        report['periodos']=conn.execute("SELECT fecha_periodo,estado FROM erp_cash_periodos WHERE deleted_at IS NULL AND fecha_periodo>='2026-01-01' AND fecha_periodo<'2027-01-01' ORDER BY 1").fetchall()
    path=ROOT/'tmp'/('auditoria_calculos_2026_'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')+'.json')
    path.write_text(json.dumps(report,default=str,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'informe':str(path),**{k:v for k,v in report.items() if k not in ('factores','icc_por_mes_empresa','diario_vs_mayor','clasificacion')},
        'resumen_icc':{'registros':sum(r['registros'] for r in report['icc_por_mes_empresa']),
            'sin_ajuste':sum(r['sin_ajuste'] for r in report['icc_por_mes_empresa']),
            'diferencias':sum(r['diferencias'] for r in report['icc_por_mes_empresa']),
            'diferencias_obra':sum(r['diferencias_obra'] for r in report['icc_por_mes_empresa'])},
        'diferencias_diario_mayor':sum(r['diferencias'] for r in report['diario_vs_mayor']),
        'diferencias_clasificacion':sum(r['diferencias'] for r in report['clasificacion'])},default=str),flush=True)

if __name__=='__main__':
    main()
