"""Comparacion de solo lectura, Divisadero noviembre 2026."""
import json
from datetime import UTC,datetime
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]

def main():
    url=dotenv_values(ROOT/'.env.production.local')['DATABASE_URL'].replace('postgresql+psycopg://','postgresql://')
    report={'fecha_utc':datetime.now(UTC).isoformat(),'solo_lectura':True}
    with psycopg.connect(url,connect_timeout=15,row_factory=dict_row,options='-c default_transaction_read_only=on') as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        c.execute("SET LOCAL statement_timeout='60s'")
        projects=c.execute("SELECT id,nombre,centro_costo,estado,deleted_at FROM proyectos WHERE nombre ILIKE '%divis%' ORDER BY id").fetchall()
        report['proyectos']=projects
        centers=list({str(p['centro_costo']) for p in projects if p['centro_costo']})
        ids=[p['id'] for p in projects]
        report['empresas']=c.execute('SELECT empresa_id,empresa_nombre FROM erp_empresas ORDER BY empresa_id').fetchall()
        report['mayor']=c.execute('''SELECT m.empresa_id,m.cuenta_codigo,a.id cuenta_id,a.cod_cuenta,a.descripcion,a.tipo,
            r.nombre rubro_contable,s.nombre subrubro_contable,o.nombre rubro_operativo,pc.nombre concepto,
            m.es_obra,trim(m.centro_costo) centro_costo,count(*) filas,
            sum(m.saldo_anterior) saldo_inicial,sum(m.total_debe) debe,sum(m.total_haber) haber,
            sum(m.total_debe+m.total_haber) movimiento,sum(m.saldo_acumulado) saldo_final,
            sum(coalesce(m.total_debe_actualizado,m.total_debe)+coalesce(m.total_haber_actualizado,m.total_haber)) actualizado
            FROM erp_libro_mayor m LEFT JOIN erp_cuentas a ON a.nro_cuenta=m.cuenta_codigo AND a.deleted_at IS NULL
            LEFT JOIN erp_rubros_contables r ON r.id=a.rubro_contable_id
            LEFT JOIN erp_subrubros_contables s ON s.id=a.subrubro_contable_id
            LEFT JOIN erp_rubros o ON o.id=a.rubro_id
            LEFT JOIN proyectos_conceptos pc ON pc.id=a.proyectos_concepto_id
            WHERE m.deleted_at IS NULL AND m.periodo_anio=2026 AND m.periodo_mes=11 AND m.nivel='subcuenta'
            AND trim(m.centro_costo)=ANY(%s) GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12 ORDER BY 1,4''',(centers,)).fetchall()
        report['presupuesto']=c.execute('''SELECT p.id,p.proyecto_id,p.fecha,a.nro_cuenta,a.cod_cuenta,a.descripcion,a.tipo,
            r.nombre rubro_contable,s.nombre subrubro_contable,o.nombre rubro_operativo,pc.nombre concepto,
            p.real_ingreso,p.real_egreso,p.ingres,p.egreso
            FROM erp_presupuestos p JOIN erp_cuentas a ON a.id=p.erp_cuenta_id
            LEFT JOIN erp_rubros_contables r ON r.id=a.rubro_contable_id
            LEFT JOIN erp_subrubros_contables s ON s.id=a.subrubro_contable_id
            LEFT JOIN erp_rubros o ON o.id=a.rubro_id
            LEFT JOIN proyectos_conceptos pc ON pc.id=a.proyectos_concepto_id
            WHERE p.deleted_at IS NULL AND p.fecha>='2026-11-01' AND p.fecha<'2026-12-01'
            AND p.proyecto_id=ANY(%s) ORDER BY p.proyecto_id,a.cod_cuenta''',(ids,)).fetchall()
        report['diario']=c.execute('''SELECT empresa_id,cuenta_codigo,es_obra,count(*) filas,sum(debe+haber) movimiento
            FROM erp_libro_diario WHERE deleted_at IS NULL AND periodo_anio=2026 AND periodo_mes=11
            AND trim(centro_costo)=ANY(%s) GROUP BY 1,2,3 ORDER BY 1,2''',(centers,)).fetchall()
    path=ROOT/'tmp'/'auditoria_divisadero_202611.json'
    path.write_text(json.dumps(report,default=str,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'informe':str(path),**report},default=str,ensure_ascii=True))

if __name__=='__main__':
    main()
