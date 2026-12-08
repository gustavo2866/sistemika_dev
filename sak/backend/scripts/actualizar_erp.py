"""Actualiza una empresa desde un CSV local y recalcula sus Mayores."""
from __future__ import annotations

import argparse
import csv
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
    parser.add_argument("--archivo", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--encoding", help="Opcional; por defecto UTF-8 con fallback Windows-1252")
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("El archivo de entorno no existe")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    load_dotenv(args.env_file, override=True)
    from app.db import engine
    from app.services.erp_actualizacion_service import ActualizacionError, actualizar_erp
    try:
        result = actualizar_erp(engine, args.empresa, args.desde, args.hasta,
                                args.archivo, encoding=args.encoding)
    except ActualizacionError as exc:
        args.report.write_text(json.dumps(exc.resultado, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"estado": "ERROR", **exc.resultado["error"]}, ensure_ascii=True))
        return 1
    except (ValueError, OSError, csv.Error) as exc:
        result = {"estado": "ERROR", "empresa_id": args.empresa,
                  "error": {"operacion": "validar_entrada", "motivo": str(exc)}}
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=True))
        return 1
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ejecucion_id": result["ejecucion_id"], "estado": result["estado"],
                      "meses": len(result["meses"]), "advertencias": len(result["advertencias"])}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
