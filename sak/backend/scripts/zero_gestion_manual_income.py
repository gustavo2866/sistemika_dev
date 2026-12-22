"""Pone en cero ingresos manuales de 5.01.01.001 con respaldo y verificacion."""
import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row


ROOT = Path(__file__).resolve().parents[1]
SCOPE = "p.deleted_at IS NULL AND c.cod_cuenta='5.01.01.001' AND p.real_ingreso<>0"


def dump(path, value):
    path.write_text(json.dumps(value, default=str, ensure_ascii=False, indent=2), encoding="utf-8")


def preserved_hash(conn):
    digest = hashlib.sha256()
    for row in conn.execute("""SELECT (to_jsonb(p)-ARRAY['real_ingreso','updated_at','version'])::text value
        FROM public.erp_presupuestos p ORDER BY id"""):
        digest.update(row["value"].encode("utf-8"))
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    url = dotenv_values(args.env_file)["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    folder = ROOT / "tmp" / ("gestion_ingreso_manual_" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    folder.mkdir(parents=True)
    report = {"estado": "PREPARANDO", "aplicar": args.apply, "cuenta": "5.01.01.001"}
    report_path = folder / "resultado.json"
    dump(report_path, report)
    try:
        with psycopg.connect(url, connect_timeout=15, row_factory=dict_row) as conn:
            conn.execute("SET LOCAL lock_timeout='15s'")
            conn.execute("SET LOCAL statement_timeout='60s'")
            conn.execute("SELECT pg_advisory_xact_lock(821670431)")
            active = conn.execute("""SELECT id,estado FROM erp_sincronizaciones
                WHERE estado IN ('PENDIENTE','EJECUTANDO','ERROR') FOR UPDATE""").fetchall()
            if active:
                raise RuntimeError("Hay una sincronizacion ERP pendiente; no se modificaron datos")
            conn.execute("LOCK TABLE public.erp_presupuestos IN SHARE ROW EXCLUSIVE MODE")
            conn.execute("LOCK TABLE public.erp_cuentas IN SHARE MODE")
            before = preserved_hash(conn)
            rows = conn.execute(f"""SELECT p.*,c.cod_cuenta FROM public.erp_presupuestos p
                JOIN public.erp_cuentas c ON c.id=p.erp_cuenta_id
                WHERE {SCOPE} ORDER BY p.proyecto_id,p.fecha,p.id""").fetchall()
            backup = folder / "presupuestos_antes.json"
            dump(backup, rows)
            ids = [row["id"] for row in rows]
            report.update(registros=len(rows), proyectos=len({r['proyecto_id'] for r in rows}),
                          ingreso_manual_anterior=sum((r['real_ingreso'] for r in rows), 0),
                          respaldo=str(backup), sha256=hashlib.sha256(backup.read_bytes()).hexdigest())
            updated = conn.execute("""UPDATE public.erp_presupuestos SET real_ingreso=0,
                updated_at=timezone('UTC',now()),version=version+1 WHERE id=ANY(%s)""", (ids,)).rowcount
            remaining = conn.execute(f"""SELECT count(*) n FROM public.erp_presupuestos p
                JOIN public.erp_cuentas c ON c.id=p.erp_cuenta_id WHERE {SCOPE}""").fetchone()["n"]
            # Solo se actualizan los IDs respaldados; los demas campos se comparan en toda la tabla.
            if updated != len(rows) or remaining or preserved_hash(conn) != before:
                raise RuntimeError("La verificacion fallo; se revierte la transaccion")
            report.update(registros_actualizados=updated, ingresos_manuales_restantes=remaining,
                          egresos_presupuestos_personal_conservados=True)
            dump(report_path, report)
            if args.apply:
                conn.commit()
                report["estado"] = "CONFIRMADO"
            else:
                conn.rollback()
                report["estado"] = "SIMULACION_REVERTIDA"
        dump(report_path, report)
        print(json.dumps({"informe": str(report_path), **report}, default=str))
    except Exception:
        report["estado"] = "ERROR_TRANSACCION_REVERTIDA"
        dump(report_path, report)
        raise


if __name__ == "__main__":
    main()
