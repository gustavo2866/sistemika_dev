"""Carga inicial del maestro. Vista previa por defecto; no carga libros ni saldos."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True, help="Archivo de entorno del destino.")
    parser.add_argument("--report", type=Path, required=True, help="JSON de salida con diferencias y huella.")
    parser.add_argument("--apply", action="store_true", help="Aplicar el maestro; requiere --expected-fingerprint.")
    parser.add_argument("--expected-fingerprint", help="Huella exacta de una vista previa revisada.")
    parser.add_argument("--recover", type=int, nargs="*", default=[], help="Números eliminados cuya recuperación se resolvió explícitamente.")
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("El archivo de entorno no existe.")
    if args.apply and not args.expected_fingerprint:
        parser.error("--apply requiere --expected-fingerprint de una vista previa revisada.")
    load_dotenv(args.env_file, override=True)
    from sqlmodel import Session
    from sqlalchemy import text
    from app.db import engine
    from app.services.erp_cuenta_initial_import_service import (
        fetch_erp_account_master, import_initial_accounts, preview_initial_accounts,
    )

    source = fetch_erp_account_master()
    with Session(engine) as session:
        if args.apply:
            result = import_initial_accounts(session, source,
                expected_fingerprint=args.expected_fingerprint, recover_numbers=args.recover)
        else:
            if engine.dialect.name == "postgresql":
                session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            result = preview_initial_accounts(session, source, recover_numbers=args.recover)
            result["aplicado"] = False
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"resumen": result["resumen"], "huella": result["huella"],
        "aplicado": result["aplicado"], "reporte": str(args.report)}, ensure_ascii=True))
    if result["conflictos"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
