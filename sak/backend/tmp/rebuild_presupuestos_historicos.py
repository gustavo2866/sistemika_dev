"""Reconstruccion puntual autorizada de reales 2024-2025; una transaccion."""
import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.erp_actualizacion_csv import STRIP_CHARACTERS

SCOPE = 't.deleted_at IS NULL AND t.empresa_id IN (1,2,5) AND t.periodo_anio IN (2024,2025)'
WORK = """EXISTS(SELECT 1 FROM public.proyectos p WHERE p.deleted_at IS NULL
    AND p.centro_costo IS NOT NULL AND p.centro_costo<>0
    AND p.centro_costo::text=btrim(t.centro_costo,%s))"""

def dump(path, value):
    path.write_text(json.dumps(value, default=str, ensure_ascii=False, indent=2), encoding='utf-8')

def fingerprint(conn, query):
    digest = hashlib.sha256()
    for row in conn.execute(query):
        digest.update(row['row'].encode('utf-8'))
        digest.update(b'\n')
    return digest.hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    folder = ROOT / 'tmp' / ('presupuestos_historicos_' + datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir()
    report = {'fecha_utc': datetime.now(UTC).isoformat(), 'aplicar': args.apply,
              'estado': 'PREPARANDO', 'alcance': 'Reales 2024-2025 y clasificacion de libros empresas 1,2,5'}
    report_path = folder / 'resultado.json'
    dump(report_path, report)
    config = dotenv_values(ROOT / '.env.production.local')
    url = config['DATABASE_URL'].replace('postgresql+psycopg://', 'postgresql://')
    try:
        with psycopg.connect(url, connect_timeout=15, row_factory=dict_row) as conn:
            conn.execute("SET LOCAL lock_timeout='15s'")
            conn.execute("SET LOCAL statement_timeout='120s'")
            conn.execute('SELECT pg_advisory_xact_lock(821670431)')
            active = conn.execute("SELECT id,estado FROM public.erp_sincronizaciones WHERE estado IN ('PENDIENTE','EJECUTANDO','ERROR') FOR UPDATE").fetchall()
            if active:
                raise RuntimeError(f'Sincronizacion pendiente: {active}')
            # Estabilizar libros, maestros y presupuesto mientras se respalda y aplica.
            conn.execute('LOCK TABLE public.erp_libro_diario,public.erp_libro_mayor,public.erp_presupuestos,public.proyectos,public.erp_cuentas,public.erp_rubros IN SHARE ROW EXCLUSIVE MODE')
            if conn.execute("SELECT 1 FROM public.erp_cash_periodos WHERE deleted_at IS NULL AND fecha_periodo>='2024-01-01' AND fecha_periodo<'2026-01-01' AND estado='CERRADO'").fetchone():
                raise RuntimeError('Existe un periodo historico cerrado')
            if conn.execute("SELECT 1 FROM public.erp_presupuestos WHERE fecha<'2026-01-01' LIMIT 1").fetchone():
                raise RuntimeError('El historico de presupuesto ya no esta vacio; revisar antes de aplicar')
            for query in (
                'SELECT centro_costo FROM public.proyectos WHERE deleted_at IS NULL AND centro_costo<>0 GROUP BY 1 HAVING count(*)>1',
                'SELECT nro_cuenta FROM public.erp_cuentas WHERE deleted_at IS NULL GROUP BY 1 HAVING count(*)>1',
            ):
                if conn.execute(query).fetchone():
                    raise RuntimeError('Maestros con claves duplicadas')
            missing = conn.execute(f'''SELECT DISTINCT t.cuenta_codigo FROM public.erp_libro_diario t
                WHERE {SCOPE} AND {WORK} AND NOT EXISTS(SELECT 1 FROM public.erp_cuentas c
                WHERE c.deleted_at IS NULL AND c.nro_cuenta=t.cuenta_codigo)''', (STRIP_CHARACTERS,)).fetchall()
            if missing:
                raise RuntimeError(f'Cuentas faltantes: {missing}')
            out_query = "SELECT row_to_json(p)::text AS row FROM public.erp_presupuestos p WHERE fecha>='2026-01-01' ORDER BY id"
            out_before = fingerprint(conn, out_query)
            backups, counts = {}, {}
            for table in ('erp_libro_diario', 'erp_libro_mayor'):
                predicate = f'{SCOPE} AND t.es_obra IS DISTINCT FROM ({WORK})'
                query = f'SELECT t.* FROM public.{table} t WHERE {predicate} ORDER BY t.id'
                rows = conn.execute(query, (STRIP_CHARACTERS,)).fetchall()
                path = folder / (table + '_antes.json')
                dump(path, rows)
                backups[table] = {'archivo': path.name, 'filas': len(rows), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            dump(folder / 'erp_presupuestos_antes.json', [])
            # Esperado independiente de las banderas actuales, con las reglas vigentes.
            conn.execute(f'''CREATE TEMP TABLE esperado ON COMMIT DROP AS
                SELECT make_date(t.periodo_anio,t.periodo_mes,1) fecha,p.id proyecto_id,c.id erp_cuenta_id,
                sum(CASE WHEN lower(btrim(coalesce(r.nombre,'')))='ingresos' THEN -(coalesce(t.debe,0)+coalesce(t.haber,0)) ELSE 0 END)::numeric(14,2) real_ingreso,
                sum(CASE WHEN lower(btrim(coalesce(r.nombre,'')))='ingresos' THEN 0 ELSE coalesce(t.debe,0)+coalesce(t.haber,0) END)::numeric(14,2) real_egreso
                FROM public.erp_libro_diario t JOIN public.proyectos p ON p.deleted_at IS NULL
                    AND p.centro_costo IS NOT NULL AND p.centro_costo<>0 AND p.centro_costo::text=btrim(t.centro_costo,%s)
                JOIN public.erp_cuentas c ON c.deleted_at IS NULL AND c.nro_cuenta=t.cuenta_codigo
                LEFT JOIN public.erp_rubros r ON r.id=c.rubro_id
                WHERE {SCOPE} GROUP BY 1,2,3
                HAVING sum(coalesce(t.debe,0)+coalesce(t.haber,0))<>0''', (STRIP_CHARACTERS,))
            for table in ('erp_libro_diario', 'erp_libro_mayor'):
                result = conn.execute(f'''UPDATE public.{table} t SET es_obra=({WORK}),
                    updated_at=timezone('UTC',now()),version=t.version+1
                    WHERE {SCOPE} AND t.es_obra IS DISTINCT FROM ({WORK})''', (STRIP_CHARACTERS, STRIP_CHARACTERS))
                counts[table] = result.rowcount
                if result.rowcount != backups[table]['filas']:
                    raise RuntimeError('Cantidad modificada difiere del respaldo')
            inserted = conn.execute('''INSERT INTO public.erp_presupuestos
                (fecha,proyecto_id,erp_cuenta_id,real_ingreso,real_egreso,egreso,ingres,obreros_cantidad,obreros_costo,created_at,updated_at,version)
                SELECT fecha,proyecto_id,erp_cuenta_id,real_ingreso,real_egreso,0,0,0,0,timezone('UTC',now()),timezone('UTC',now()),1 FROM esperado''').rowcount
            mismatch = conn.execute('''SELECT count(*) n FROM esperado e FULL JOIN
                (SELECT * FROM public.erp_presupuestos WHERE fecha<'2026-01-01' AND deleted_at IS NULL) p
                USING(fecha,proyecto_id,erp_cuenta_id)
                WHERE e.proyecto_id IS NULL OR p.id IS NULL OR e.real_ingreso IS DISTINCT FROM p.real_ingreso
                OR e.real_egreso IS DISTINCT FROM p.real_egreso OR p.egreso<>0 OR p.ingres<>0
                OR p.obreros_cantidad<>0 OR p.obreros_costo<>0''').fetchone()['n']
            if mismatch or fingerprint(conn, out_query) != out_before:
                raise RuntimeError('Fallo de conciliacion o cambio fuera del alcance')
            for table in ('erp_libro_diario','erp_libro_mayor'):
                if conn.execute(f'SELECT 1 FROM public.{table} t WHERE {SCOPE} AND t.es_obra IS DISTINCT FROM ({WORK}) LIMIT 1', (STRIP_CHARACTERS,)).fetchone():
                    raise RuntimeError('Clasificacion no coincide con proyectos')
            summary = conn.execute('''SELECT extract(year from fecha)::int anio,count(*) registros,
                count(distinct proyecto_id) proyectos,sum(real_ingreso) real_ingreso,sum(real_egreso) real_egreso
                FROM public.erp_presupuestos WHERE fecha<'2026-01-01' AND deleted_at IS NULL GROUP BY 1 ORDER BY 1''').fetchall()
            report.update(estado='VERIFICADO_ANTES_DE_COMMIT', respaldo=backups,
                clasificados=counts, insertados=inserted, diferencias=mismatch,
                presupuesto_2026_mas_sin_cambios=True,resumen=summary)
            dump(report_path, report)
            if args.apply:
                conn.commit()
                report['estado']='CONFIRMADO'
            else:
                conn.rollback()
                report['estado']='SIMULACION_REVERTIDA'
        dump(report_path, report)
        print(json.dumps({'informe':str(report_path),**report},default=str,ensure_ascii=True), flush=True)
    except Exception as exc:
        report.update(estado='ERROR_REVISAR',error=str(exc))
        dump(report_path,report)
        raise

if __name__ == '__main__':
    main()
