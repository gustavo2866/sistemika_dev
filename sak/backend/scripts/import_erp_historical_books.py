"""Copia directamente Diario y Mayor (subcuenta) de 2024-2025, todas las empresas."""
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
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--empresas", type=int, nargs="+", help="Limitar la copia y sustitución a estas empresas.")
    args = parser.parse_args()
    if not args.env_file.is_file():
        parser.error("El archivo de entorno no existe")
    # Preparar el destino del informe antes de iniciar la transacción.
    args.report.parent.mkdir(parents=True, exist_ok=True)
    load_dotenv(args.env_file, override=True)
    import psycopg
    from app.models.erp.libro_diario_sync import get_dest_url, get_source_connection_kwargs
    from app.services.erp_historical_import_service import copy_historical_books

    with psycopg.connect(**get_source_connection_kwargs(), connect_timeout=20) as source:
        with psycopg.connect(get_dest_url(), connect_timeout=20) as destination:
            result = copy_historical_books(source, destination, company_ids=args.empresas)
    args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
