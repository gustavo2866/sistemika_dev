"""Reintenta una Actualización ERP en ERROR desde el primer mes pendiente."""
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
    parser.add_argument("--ejecucion", required=True, type=int)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("El archivo de entorno no existe")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    load_dotenv(args.env_file, override=True)
    from app.db import engine
    from app.services.erp_actualizacion_service import ActualizacionError, reanudar_actualizacion
    try:
        result = reanudar_actualizacion(engine, args.ejecucion)
    except ActualizacionError as exc:
        args.report.write_text(json.dumps(exc.resultado, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(exc.resultado["error"], ensure_ascii=True))
        return 1
    except (ValueError, OSError) as exc:
        args.report.write_text(json.dumps({"estado": "ERROR", "error": str(exc)}, indent=2), encoding="utf-8")
        print(str(exc))
        return 1
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ejecucion_id": result["ejecucion_id"], "estado": result["estado"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
