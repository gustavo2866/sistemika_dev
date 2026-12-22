"""Concilia reales por mes/proyecto/cuenta. Historico o --anio. Solo lectura."""
import argparse
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
TOLERANCE = Decimal('0.005')

QUERY = """WITH presupuesto AS (
    SELECT date_trunc('month',b.fecha)::date mes,b.proyecto_id,b.erp_cuenta_id cuenta_id,
        sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos'
            THEN b.real_ingreso ELSE 0 END) ingreso,
        sum(b.real_egreso) egreso,
        sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))<>'ingresos'
            THEN b.real_ingreso ELSE 0 END) ingreso_manual
    FROM erp_presupuestos b
    LEFT JOIN erp_cuentas c ON c.id=b.erp_cuenta_id
    LEFT JOIN erp_rubros r ON r.id=c.rubro_id
    WHERE b.deleted_at IS NULL AND b.fecha<'2026-01-01'
    GROUP BY 1,2,3
), mayor AS (
    SELECT make_date(m.periodo_anio,m.periodo_mes,1) mes,p.id proyecto_id,c.id cuenta_id,
        sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos'
            THEN -(coalesce(m.total_debe,0)+coalesce(m.total_haber,0)) ELSE 0 END) ingreso,
        sum(CASE WHEN lower(trim(coalesce(r.nombre,'')))='ingresos'
            THEN 0 ELSE coalesce(m.total_debe,0)+coalesce(m.total_haber,0) END) egreso
    FROM erp_libro_mayor m
    JOIN proyectos p ON p.deleted_at IS NULL AND p.centro_costo<>0
        AND p.centro_costo::text=trim(m.centro_costo)
    JOIN erp_cuentas c ON c.deleted_at IS NULL AND c.tipo='Resultado'
        AND c.nro_cuenta=m.cuenta_codigo
    LEFT JOIN erp_rubros r ON r.id=c.rubro_id
    WHERE m.deleted_at IS NULL AND m.periodo_anio<2026
        AND m.empresa_id IN(1,2,5) AND lower(m.nivel)='subcuenta'
    GROUP BY 1,2,3
)
SELECT coalesce(b.mes,m.mes) mes,coalesce(b.proyecto_id,m.proyecto_id) proyecto_id,
    p.nombre proyecto,coalesce(b.cuenta_id,m.cuenta_id) cuenta_id,c.nro_cuenta,c.descripcion,
    coalesce(b.ingreso,0) presupuesto_ingreso,coalesce(m.ingreso,0) mayor_ingreso,
    coalesce(b.egreso,0) presupuesto_egreso,coalesce(m.egreso,0) mayor_egreso,
    coalesce(b.ingreso_manual,0) ingreso_manual,
    coalesce(b.ingreso,0)-coalesce(m.ingreso,0) diferencia_ingreso,
    coalesce(b.egreso,0)-coalesce(m.egreso,0) diferencia_egreso
FROM presupuesto b FULL JOIN mayor m USING(mes,proyecto_id,cuenta_id)
LEFT JOIN proyectos p ON p.id=coalesce(b.proyecto_id,m.proyecto_id)
LEFT JOIN erp_cuentas c ON c.id=coalesce(b.cuenta_id,m.cuenta_id)
ORDER BY 1,2,4"""

CONTROLS = {
    'cobertura_mayor': """SELECT periodo_anio,empresa_id,count(*) filas,
        min(periodo_mes) primer_mes,max(periodo_mes) ultimo_mes
        FROM erp_libro_mayor WHERE deleted_at IS NULL AND periodo_anio<2026
        AND empresa_id IN(1,2,5) AND lower(nivel)='subcuenta' GROUP BY 1,2 ORDER BY 1,2""",
    'centros_duplicados': """SELECT centro_costo,count(*) filas FROM proyectos
        WHERE deleted_at IS NULL AND centro_costo<>0 GROUP BY 1 HAVING count(*)>1""",
    'cuentas_duplicadas': """SELECT nro_cuenta,count(*) filas FROM erp_cuentas
        WHERE deleted_at IS NULL GROUP BY 1 HAVING count(*)>1""",
    'cuentas_mayor_sin_maestro': """SELECT m.cuenta_codigo,count(*) filas
        FROM erp_libro_mayor m WHERE m.deleted_at IS NULL AND m.periodo_anio<2026
        AND m.empresa_id IN(1,2,5) AND lower(m.nivel)='subcuenta'
        AND EXISTS(SELECT 1 FROM proyectos p WHERE p.deleted_at IS NULL
            AND p.centro_costo<>0 AND p.centro_costo::text=trim(m.centro_costo))
        AND NOT EXISTS(SELECT 1 FROM erp_cuentas c WHERE c.deleted_at IS NULL
            AND c.nro_cuenta=m.cuenta_codigo) GROUP BY 1 ORDER BY 1""",
    'reales_fuera_resultado': """SELECT b.id,b.fecha,b.proyecto_id,b.erp_cuenta_id,c.tipo,
        b.real_ingreso,b.real_egreso FROM erp_presupuestos b
        LEFT JOIN erp_cuentas c ON c.id=b.erp_cuenta_id
        WHERE b.deleted_at IS NULL AND b.fecha<'2026-01-01'
        AND (c.id IS NULL OR c.deleted_at IS NOT NULL OR c.tipo IS DISTINCT FROM 'Resultado')
        AND (b.real_ingreso<>0 OR b.real_egreso<>0) ORDER BY b.id""",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--anio', type=int, help='Verificar solo este anio; por defecto, anteriores a 2026')
    args = parser.parse_args()
    if args.anio is not None and not 1 <= args.anio <= 9998:
        parser.error('Anio fuera de rango')

    def scoped(query):
        if args.anio is None:
            return query
        return query.replace("b.fecha<'2026-01-01'",
                             f"b.fecha>='{args.anio:04d}-01-01' AND b.fecha<'{args.anio + 1:04d}-01-01'") \
                    .replace('periodo_anio<2026', f'periodo_anio={args.anio}')

    url = dotenv_values(ROOT / '.env.production.local')['DATABASE_URL'].replace(
        'postgresql+psycopg://', 'postgresql://')
    with psycopg.connect(url, connect_timeout=15, row_factory=dict_row,
                         options='-c default_transaction_read_only=on') as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        conn.execute("SET LOCAL statement_timeout='90s'")
        rows = conn.execute(scoped(QUERY)).fetchall()
        controls = {name: conn.execute(scoped(query)).fetchall() for name, query in CONTROLS.items()}
        coverage = conn.execute(scoped("""SELECT periodo_anio,periodo_mes,empresa_id,count(*) filas
            FROM erp_libro_mayor WHERE deleted_at IS NULL AND periodo_anio<2026
            AND empresa_id IN(1,2,5) AND lower(nivel)='subcuenta'
            GROUP BY 1,2,3 ORDER BY 1,2,3""")).fetchall()
    differences = [r for r in rows if abs(r['diferencia_ingreso']) > TOLERANCE
                   or abs(r['diferencia_egreso']) > TOLERANCE]
    summary = []
    for year in sorted({r['mes'].year for r in rows}):
        selected = [r for r in rows if r['mes'].year == year]
        summary.append({'anio': year, 'combinaciones': len(selected),
                        'proyectos': len({r['proyecto_id'] for r in selected}),
                        'meses': len({r['mes'] for r in selected}),
                        **{key: sum(r[key] for r in selected) for key in (
                            'presupuesto_ingreso', 'mayor_ingreso', 'presupuesto_egreso',
                            'mayor_egreso', 'ingreso_manual')}})
    report = {'fecha_utc': datetime.now(UTC).isoformat(), 'solo_lectura': True,
              'origen': 'Mayor local ERP; importes nominales; empresas 1,2,5; cuentas Resultado vigentes',
              'alcance': f'Anio {args.anio}; mes/proyecto/cuenta' if args.anio else 'Todos los periodos anteriores a 2026; mes/proyecto/cuenta',
              'tolerancia': str(TOLERANCE), 'combinaciones': len(rows), 'resumen': summary,
              'diferencias': differences, 'controles': controls, 'cobertura_mensual': coverage, 'detalle': rows}
    scope_name = str(args.anio) if args.anio else 'historico'
    path = ROOT / 'tmp' / f'conciliacion_presupuesto_{scope_name}_mayor_produccion.json'
    path.write_text(json.dumps(report, default=str, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'informe': str(path), **{k: v for k, v in report.items() if k != 'detalle'}},
                     default=str, ensure_ascii=True), flush=True)
    if not rows or differences or any(v for k, v in controls.items() if k != 'cobertura_mayor'):
        raise RuntimeError('Conciliacion con diferencias o controles pendientes; revisar informe')


if __name__ == '__main__':
    main()
