"""Read-only diagnostic of production cash balances and local source coverage."""
import json
from compare_erp_data import connect


def main():
    with connect('.env.production.local') as conn:
        queries = {
            'periods': "SELECT fecha_periodo, estado, diario_cash_importado, mayor_cash_importado, movimientos_count, saldos_count, ultima_sincronizacion FROM erp_cash_periodos WHERE deleted_at IS NULL AND fecha_periodo BETWEEN '2026-01-01' AND '2026-12-01' ORDER BY fecha_periodo",
            'fondos': "SELECT DISTINCT m.nro_cta FROM erp_cash_map m JOIN erp_cash_cuentas c ON c.id=m.map_debe_id WHERE m.deleted_at IS NULL AND c.deleted_at IS NULL AND upper(trim(c.tipo))='FONDO' ORDER BY 1",
        }
        for table in ('erp_libro_diario', 'erp_cash_diarios'):
            queries[table] = f"SELECT periodo_mes, count(*), count(*) FILTER (WHERE empresa_id IN (1,2,5)) AS cash_rows FROM {table} WHERE deleted_at IS NULL AND periodo_anio=2026 GROUP BY 1 ORDER BY 1"
        for table in ('erp_libro_mayor', 'erp_cash_saldos'):
            queries[table] = f"""WITH fondos AS (SELECT DISTINCT m.nro_cta FROM erp_cash_map m JOIN erp_cash_cuentas c ON c.id=m.map_debe_id WHERE m.deleted_at IS NULL AND c.deleted_at IS NULL AND upper(trim(c.tipo))='FONDO')
                SELECT periodo_mes, count(*) AS rows, sum(saldo_anterior) AS anterior, sum(saldo_periodo) AS movimiento, sum(saldo_acumulado) AS final
                FROM {table} WHERE deleted_at IS NULL AND periodo_anio=2026 AND empresa_id IN (1,2,5) AND nivel='subcuenta' AND cuenta_codigo IN (SELECT nro_cta FROM fondos) GROUP BY 1 ORDER BY 1"""
        for name, query in queries.items():
            cursor = conn.execute(query)
            columns = [col.name for col in cursor.description]
            print(json.dumps({name: [dict(zip(columns, row)) for row in cursor]}, default=str), flush=True)


if __name__ == '__main__':
    main()
