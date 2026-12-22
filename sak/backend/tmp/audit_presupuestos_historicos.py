"""Auditoria de presupuesto historico. Conexion y transaccion de solo lectura."""
import json
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]

def main():
    config = dotenv_values(ROOT / '.env.production.local')
    url = config['DATABASE_URL'].replace('postgresql+psycopg://', 'postgresql://')
    report = {'fecha_utc': datetime.now(UTC).isoformat(), 'solo_lectura': True}
    queries = {
        'reconstruccion_por_anio': """WITH movimientos AS (
            SELECT ld.periodo_anio,ld.periodo_mes,p.id proyecto_id,c.id cuenta_id,
                sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos'
                    THEN -(coalesce(ld.debe,0)+coalesce(ld.haber,0)) ELSE 0 END) ingreso,
                sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos'
                    THEN 0 ELSE coalesce(ld.debe,0)+coalesce(ld.haber,0) END) egreso,
                count(*) lineas
            FROM erp_libro_diario ld JOIN proyectos p ON p.deleted_at IS NULL
                AND p.centro_costo IS NOT NULL AND p.centro_costo<>0
                AND p.centro_costo::text=trim(ld.centro_costo)
            JOIN erp_cuentas c ON c.deleted_at IS NULL AND c.nro_cuenta=ld.cuenta_codigo
            LEFT JOIN erp_rubros r ON r.id=c.rubro_id
            WHERE ld.deleted_at IS NULL AND ld.periodo_anio<2026 AND ld.empresa_id IN (1,2,5)
            GROUP BY 1,2,3,4)
            SELECT periodo_anio,count(*) combinaciones_mes_proyecto_cuenta,
                count(*) FILTER(WHERE ingreso<>0 OR egreso<>0) combinaciones_con_importe,
                count(distinct proyecto_id) proyectos,count(distinct periodo_mes) meses,
                sum(lineas) imputaciones,sum(ingreso) real_ingreso,sum(egreso) real_egreso
            FROM movimientos GROUP BY 1 ORDER BY 1""",
        'cuentas_faltantes_con_centro_proyecto': """SELECT ld.periodo_anio,ld.cuenta_codigo,count(*) filas,
            sum(coalesce(ld.debe,0)+coalesce(ld.haber,0)) importe
            FROM erp_libro_diario ld
            WHERE ld.deleted_at IS NULL AND ld.periodo_anio<2026 AND ld.empresa_id IN (1,2,5)
            AND EXISTS(SELECT 1 FROM proyectos p WHERE p.deleted_at IS NULL AND p.centro_costo<>0
                AND p.centro_costo::text=trim(ld.centro_costo))
            AND NOT EXISTS(SELECT 1 FROM erp_cuentas c WHERE c.deleted_at IS NULL AND c.nro_cuenta=ld.cuenta_codigo)
            GROUP BY 1,2 ORDER BY 1,2""",
        'centros_duplicados': """SELECT centro_costo,array_agg(id ORDER BY id) proyectos
            FROM proyectos WHERE deleted_at IS NULL AND centro_costo IS NOT NULL AND centro_costo<>0
            GROUP BY 1 HAVING count(*)>1""",
        'cuentas_duplicadas': """SELECT nro_cuenta,count(*) filas FROM erp_cuentas
            WHERE deleted_at IS NULL GROUP BY 1 HAVING count(*)>1""",
        'presupuestos_eliminados_historicos': """SELECT count(*) filas FROM erp_presupuestos
            WHERE fecha<'2026-01-01' AND deleted_at IS NOT NULL""",
        'presupuestos_por_anio': """SELECT extract(year from fecha)::int anio, count(*) filas,
            count(*) FILTER (WHERE real_egreso<>0 OR real_ingreso<>0) filas_con_reales,
            sum(real_egreso) real_egreso, sum(real_ingreso) real_ingreso,
            sum(egreso) plan_egreso, sum(ingres) plan_ingreso,
            min(updated_at) actualizado_desde,max(updated_at) actualizado_hasta
            FROM erp_presupuestos WHERE deleted_at IS NULL GROUP BY 1 ORDER BY 1""",
        'diario_historico': """SELECT periodo_anio,empresa_id,count(*) filas,
            count(*) FILTER(WHERE es_obra) filas_obra,
            min(fecha) desde,max(fecha) hasta
            FROM erp_libro_diario WHERE deleted_at IS NULL AND periodo_anio<2026
            GROUP BY 1,2 ORDER BY 1,2""",
        'periodos_historicos': """SELECT fecha_periodo,estado FROM erp_cash_periodos
            WHERE deleted_at IS NULL AND fecha_periodo<'2026-01-01' ORDER BY 1""",
        'columnas_clasificacion': """SELECT table_name,column_name FROM information_schema.columns
            WHERE table_schema='public' AND table_name IN ('erp_cuentas','erp_subrubros_contables')
            ORDER BY table_name,ordinal_position""",
    }
    with psycopg.connect(url, connect_timeout=15, row_factory=dict_row, options='-c default_transaction_read_only=on') as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        conn.execute("SET LOCAL statement_timeout = '60s'")
        for name, query in queries.items():
            report[name] = conn.execute(query).fetchall()
    path = ROOT / 'tmp' / 'auditoria_presupuestos_historicos_produccion.json'
    path.write_text(json.dumps(report,default=str,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,default=str,ensure_ascii=True))

if __name__ == '__main__':
    main()
