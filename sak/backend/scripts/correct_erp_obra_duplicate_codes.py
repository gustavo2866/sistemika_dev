"""Corrige seis codigos temporales de obra; vista previa salvo --apply."""
import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CHANGES = {
    1836: ("5.01.10.002", "5.01.10.102"),
    2902: ("5.01.06.003", "5.01.06.103"),
    2986: ("5.01.07.003", "5.01.07.103"),
    3003: ("5.01.08.003", "5.01.08.103"),
    3008: ("5.01.09.003", "5.01.09.103"),
    3902: ("5.01.10.002", "5.01.10.202"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("No existe el archivo de entorno")
    # No heredar accidentalmente la conexion de otro ambiente.
    from dotenv import dotenv_values
    if not dotenv_values(args.env_file).get("DATABASE_URL"):
        parser.error("El archivo debe definir DATABASE_URL")
    load_dotenv(args.env_file, override=True)
    from app.db import engine

    report = {"aplicado": False, "cambios": []}
    backup = None
    with engine.begin() as connection:
        if not args.apply:
            connection.execute(text("SET TRANSACTION READ ONLY"))
        connection.execute(text("SET LOCAL lock_timeout = '10s'"))
        connection.execute(text("SET LOCAL statement_timeout = '20s'"))
        if args.apply:
            connection.execute(text("LOCK TABLE erp_cuentas IN SHARE ROW EXCLUSIVE MODE"))
        before = [dict(r) for r in connection.execute(
            text("SELECT * FROM erp_cuentas ORDER BY nro_cuenta")
        ).mappings()]
        by_number = {r["nro_cuenta"]: r for r in before}
        for number, (old, new) in CHANGES.items():
            row = by_number.get(number)
            if row is None or row["deleted_at"] is not None or row["cod_cuenta"] not in (old, new):
                raise ValueError(f"Cuenta {number}: estado inesperado; no se aplica ningun cambio")
            if any(r["cod_cuenta"] == new and r["nro_cuenta"] != number for r in before):
                raise ValueError(f"Codigo ocupado: {new}")
            if row["cod_cuenta"] == old:
                report["cambios"].append({"nro_cuenta": number, "anterior": old, "nuevo": new})
        if args.apply:
            folder = ROOT / "tmp"
            folder.mkdir(exist_ok=True)
            backup = folder / f"correccion_codigos_obra_{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.json"
            report["antes"] = before
            backup.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
            for change in report["cambios"]:
                result = connection.execute(text("""
                    UPDATE erp_cuentas SET cod_cuenta=:nuevo,
                        updated_at=CURRENT_TIMESTAMP, version=version+1
                    WHERE nro_cuenta=:nro_cuenta AND cod_cuenta=:anterior
                """), change)
                if result.rowcount != 1:
                    raise ValueError("No se actualizo exactamente una cuenta")
            after = [dict(r) for r in connection.execute(
                text("SELECT * FROM erp_cuentas ORDER BY nro_cuenta")
            ).mappings()]
            expected = {r["nro_cuenta"]: dict(r) for r in before}
            for change in report["cambios"]:
                expected[change["nro_cuenta"]]["cod_cuenta"] = change["nuevo"]
            for row in after:
                previous = expected[row["nro_cuenta"]]
                for field in ("updated_at", "version"):
                    if row["nro_cuenta"] in {c["nro_cuenta"] for c in report["cambios"]}:
                        previous[field] = row[field]
                if row != previous:
                    raise ValueError("Se detectaron cambios fuera del alcance")
            if len(before) != len(after):
                raise ValueError("Cambio inesperado en la cantidad de cuentas")
    # Solo informar aplicado despues del commit.
    report["aplicado"] = args.apply
    if backup:
        backup.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({"aplicado": report["aplicado"], "cambios": report["cambios"],
                      "respaldo": str(backup) if backup else None}))


if __name__ == "__main__":
    main()
