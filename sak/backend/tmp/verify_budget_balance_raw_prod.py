"""Conciliacion directa de presupuesto contra resultado Balance, solo lectura."""
import json
from datetime import UTC,datetime
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]

QUERY="""WITH presupuesto AS (
    SELECT date_trunc('month',b.fecha)::date mes,b.proyecto_id,
        sum(b.real_ingreso-b.real_egreso) resultado_tabla,
        sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos'
            THEN b.real_ingreso ELSE 0 END)-sum(b.real_egreso) resultado_contable,
        sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))<>'ingresos'
            THEN b.real_ingreso ELSE 0 END) ingreso_manual
    FROM erp_presupuestos b JOIN proyectos p ON p.id=b.proyecto_id AND p.deleted_at IS NULL
    JOIN erp_cuentas c ON c.id=b.erp_cuenta_id
    LEFT JOIN erp_rubros r ON r.id=c.rubro_id
    WHERE b.deleted_at IS NULL AND b.fecha>='2024-01-01' AND b.fecha<'2027-01-01'
    GROUP BY 1,2), balance AS (
    SELECT make_date(m.periodo_anio,m.periodo_mes,1) mes,p.id proyecto_id,
        -sum(m.total_debe+m.total_haber) resultado
    FROM erp_libro_mayor m JOIN proyectos p ON p.deleted_at IS NULL AND p.centro_costo<>0
        AND p.centro_costo::text=trim(m.centro_costo)
    JOIN erp_cuentas c ON c.deleted_at IS NULL AND c.nro_cuenta=m.cuenta_codigo AND c.tipo='Resultado'
    WHERE m.deleted_at IS NULL AND m.periodo_anio IN (2024,2025,2026) AND m.empresa_id IN(1,2,5)
        AND m.nivel='subcuenta'
    GROUP BY 1,2)
SELECT coalesce(b.mes,m.mes) mes,coalesce(b.proyecto_id,m.proyecto_id) proyecto_id,p.nombre,
    coalesce(b.resultado_tabla,0) resultado_tabla,coalesce(b.resultado_contable,0) resultado_contable,
    coalesce(b.ingreso_manual,0) ingreso_manual,coalesce(m.resultado,0) resultado_balance,
    coalesce(b.resultado_tabla,0)-coalesce(m.resultado,0) diferencia_tabla,
    coalesce(b.resultado_contable,0)-coalesce(m.resultado,0) diferencia_contable
FROM presupuesto b FULL JOIN balance m USING(mes,proyecto_id)
JOIN proyectos p ON p.id=coalesce(b.proyecto_id,m.proyecto_id)
ORDER BY 1,2"""

def main():
    url=dotenv_values(ROOT/'.env.production.local')['DATABASE_URL'].replace('postgresql+psycopg://','postgresql://')
    with psycopg.connect(url,connect_timeout=15,row_factory=dict_row,options='-c default_transaction_read_only=on') as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        c.execute("SET LOCAL statement_timeout='90s'")
        rows=c.execute(QUERY).fetchall()
        nonresults=c.execute("""SELECT count(*) n FROM erp_presupuestos p JOIN erp_cuentas c ON c.id=p.erp_cuenta_id
            WHERE p.deleted_at IS NULL AND (c.deleted_at IS NOT NULL OR c.tipo IS DISTINCT FROM 'Resultado')
            AND (p.real_ingreso<>0 OR p.real_egreso<>0)""").fetchone()['n']
    report={'fecha_utc':datetime.now(UTC).isoformat(),'solo_lectura':True,'combinaciones':len(rows),
        'diferencias_contables':[r for r in rows if abs(r['diferencia_contable'])>.005],
        'diferencias_suma_directa_tabla':[r for r in rows if abs(r['diferencia_tabla'])>.005],
        'reales_fuera_resultado':nonresults,
        'divisadero_noviembre':[r for r in rows if r['proyecto_id']==9 and str(r['mes'])=='2026-11-01'],
        'detalle':rows}
    path=ROOT/'tmp'/'conciliacion_directa_presupuesto_balance_produccion.json'
    path.write_text(json.dumps(report,default=str,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'informe':str(path),**{k:v for k,v in report.items() if k!='detalle'}},default=str),flush=True)

if __name__=='__main__':
    main()
