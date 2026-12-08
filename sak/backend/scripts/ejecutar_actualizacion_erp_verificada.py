"""Ejecución operativa mes/empresa y contraste de cada mes contra ERP (solo lectura)."""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path
from time import monotonic

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.erp_actualizacion_csv import periodo, subcuenta_mayor, texto

FILES = {1: "batia", 2: "norfork", 3: "guare", 4: "torres", 5: "wercolich"}
AMOUNTS = ("total_debe", "total_haber", "saldo_anterior", "saldo_periodo", "saldo_acumulado")


def amounts_by_key(rows):
    result = defaultdict(lambda: [Decimal(0) for _ in AMOUNTS])
    for row in rows:
        key = (int(row[0]), texto(row[1]), subcuenta_mayor(row[2]), texto(row[3]))
        for index, value in enumerate(row[4:]):
            result[key][index] += Decimal(value or 0)
    return result


def comparison(local_rows, source_rows):
    local, source = amounts_by_key(local_rows), amounts_by_key(source_rows)
    differences, zero_only = [], 0
    for key in sorted(local.keys() | source.keys(), key=str):
        left, right = local.get(key, [Decimal(0)] * 5), source.get(key, [Decimal(0)] * 5)
        if left != right:
            differences.append({"cuenta": key[0], "tipo_subcuenta": key[1],
                "nro_subcuenta": key[2], "centro_costo": key[3],
                "campos": {field: {"local": str(a), "erp": str(b), "diferencia": str(a-b)}
                           for field, a, b in zip(AMOUNTS, left, right) if a != b}})
        elif key not in local or key not in source:
            zero_only += 1
    return {"filas_locales": len(local_rows), "filas_erp": len(source_rows),
            "grupos_locales": len(local), "grupos_erp": len(source),
            "grupos_solo_cero": zero_only, "diferencias": differences,
            "totales_locales": {field: str(sum((v[i] for v in local.values()), Decimal(0))) for i, field in enumerate(AMOUNTS)},
            "totales_erp": {field: str(sum((v[i] for v in source.values()), Decimal(0))) for i, field in enumerate(AMOUNTS)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--desde", type=periodo, default=date(2026, 1, 1))
    parser.add_argument("--hasta", type=periodo, default=date(2026, 11, 1))
    args = parser.parse_args()
    load_dotenv(args.env_file, override=True)
    import psycopg
    from sqlalchemy import text
    from sqlmodel import Session
    from app.db import engine
    from app.models.base import current_utc_time
    from app.models.erp.actualizacion import ErpActualizacion
    from app.models.erp.libro_diario_sync import get_source_connection_kwargs
    from app.services.erp_actualizacion_csv import leer_csv, meses
    from app.services.erp_actualizacion_service import (
        _start, _lock, _invalidation, _marker, actualizar_diario_mes, recalcular_mayor_mes,
    )

    start, end = args.desde, args.hasta
    if start > end:
        parser.error("--desde debe ser anterior o igual a --hasta")
    root = Path(__file__).resolve().parents[1]
    report = {"estado": "EJECUTANDO", "desde": str(start), "hasta": str(end), "ejecuciones": {}, "meses": []}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    def save():
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    runs, inputs = {}, {}
    month, company, operation = start, None, "preparacion"
    try:
        for company, name in FILES.items():
            inputs[company] = leer_csv(root / "data" / "erp" / f"reporte_diario_operativo {name}.CSV", start, end)
            runs[company] = _start(engine, company, start, end, inputs[company])
        report["ejecuciones"] = runs
        save()
        for month in meses(start, end):
            summary = {"periodo": month.strftime("%Y-%m"), "empresas": {}}
            report["meses"].append(summary)
            for company in FILES:
                began = monotonic()
                operation = "actualizar_diario"
                with Session(engine) as session, session.begin(), localcontext() as ctx:
                    ctx.prec = 80
                    _lock(session)
                    _invalidation(session, company, month, end, runs[company])
                    warnings = []
                    outcome = actualizar_diario_mes(session, company, month, inputs[company], warnings)
                    operation = "recalcular_mayor"
                    count = recalcular_mayor_mes(session, company, month)
                    marker = _marker(session, company, month)
                    marker.mayor_vigente = True
                    session.add(marker)
                    outcome.update(periodo=month.strftime("%Y-%m"), mayor=count, etapa="VENTANA")
                    run = session.get(ErpActualizacion, runs[company])
                    result = dict(run.resultado)
                    result["meses"] = [*result["meses"], outcome]
                    result["advertencias"] = [*result["advertencias"], *warnings]
                    run.resultado, run.updated_at = result, current_utc_time()
                    session.add(run)
                summary["empresas"][company] = {"diario": outcome["movimientos"], "mayor": count,
                    "advertencias": len(warnings), "segundos": round(monotonic()-began, 2)}
                save()
                print(f"{month:%Y-%m} empresa {company}: Diario {outcome['movimientos']}, Mayor {count}, {monotonic()-began:.1f}s", flush=True)
            operation = "comparar_erp"
            with psycopg.connect(**get_source_connection_kwargs(), connect_timeout=20) as source:
                source.read_only = True
                source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                for company in FILES:
                    query = "SELECT cuenta_codigo,tipo_subcuenta,nro_subcuenta,centro_costo," + ",".join(AMOUNTS)
                    origin = source.execute(query + " FROM public.libro_mayor WHERE empresa_id=%s AND periodo_anio=%s AND periodo_mes=%s AND nivel='subcuenta'", (company, month.year, month.month)).fetchall()
                    with engine.connect() as local:
                        rows = local.execute(text(query + " FROM public.erp_libro_mayor WHERE empresa_id=:empresa AND periodo_anio=:anio AND periodo_mes=:mes AND nivel='subcuenta' AND deleted_at IS NULL"), {"empresa": company, "anio": month.year, "mes": month.month}).all()
                    with localcontext() as ctx:
                        ctx.prec = 80
                        checked = comparison(rows, origin)
                    summary["empresas"][company]["comparacion"] = checked
                    print(f"{month:%Y-%m} empresa {company}: {len(checked['diferencias'])} grupos con diferencias", flush=True)
            save()
            if any(item["comparacion"]["diferencias"] for item in summary["empresas"].values()):
                company = next(key for key, item in summary["empresas"].items() if item["comparacion"]["diferencias"])
                raise ValueError(f"Diferencias con Mayor ERP en {month:%Y-%m}; se detiene antes del mes siguiente")
            print(f"MES {month:%Y-%m} VERIFICADO", flush=True)
        report["estado"] = "COMPLETA"
        with Session(engine) as session:
            for run_id in runs.values():
                run = session.get(ErpActualizacion, run_id)
                run.estado = "COMPLETA"
                session.add(run)
            session.commit()
        save()
        return 0
    except Exception as exc:
        report["estado"] = "ERROR"
        report["error"] = {"empresa_id": company, "periodo": month.strftime("%Y-%m"), "operacion": operation, "motivo": str(exc)}
        save()
        with Session(engine) as session:
            for run_id in runs.values():
                run = session.get(ErpActualizacion, run_id)
                result = dict(run.resultado)
                result["error"] = report["error"]
                run.estado, run.resultado = "ERROR", result
                session.add(run)
            session.commit()
        print(json.dumps(report["error"], ensure_ascii=True), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
