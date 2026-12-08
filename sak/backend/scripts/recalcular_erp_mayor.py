"""Recalcula el Mayor exclusivamente con datos locales, sin leer CSV ni ERP."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--empresa", required=True, type=int)
    parser.add_argument("--desde", required=True)
    parser.add_argument("--hasta", required=True)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("El archivo de entorno no existe")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    load_dotenv(args.env_file, override=True)
    from app.db import engine
    from app.services.erp_actualizacion_service import ActualizacionError, recalcular_mayor
    try:
        result = recalcular_mayor(engine, args.empresa, args.desde, args.hasta)
    except ActualizacionError as exc:
        args.report.write_text(json.dumps(exc.resultado, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"estado": "ERROR", **exc.resultado["error"]}, ensure_ascii=True))
        return 1
    except ValueError as exc:
        args.report.write_text(json.dumps({"estado": "ERROR", "error": str(exc)}, indent=2), encoding="utf-8")
        print(str(exc))
        return 1
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ejecucion_id": result["ejecucion_id"], "estado": result["estado"], "meses": len(result["meses"])}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
