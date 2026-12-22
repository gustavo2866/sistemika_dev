"""Carga las trece metas iniciales en settings sin sobrescribir valores existentes."""
import argparse
import json
import os
from pathlib import Path
import sys

from dotenv import dotenv_values
from sqlmodel import Session, create_engine, select


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', required=True, type=Path, help='Archivo del ambiente de destino')
    parser.add_argument('--apply', action='store_true', help='Confirmar solo claves ausentes; por defecto, solo lectura')
    args = parser.parse_args()
    config = dotenv_values(args.env_file)
    if not config.get('DATABASE_URL'):
        parser.error('El archivo de ambiente no contiene DATABASE_URL')
    os.environ['DATABASE_URL'] = config['DATABASE_URL']
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.models.setting import Setting
    from app.services.erp_business_health_service import seed_targets, setting_definitions

    url = config['DATABASE_URL'].replace('postgresql://', 'postgresql+psycopg://')
    options = {'connect_timeout': 15}
    if not args.apply:
        options['options'] = '-c default_transaction_read_only=on'
    engine = create_engine(url, echo=False, connect_args=options)
    with Session(engine) as session:
        definitions = setting_definitions()
        existing = set(session.exec(select(Setting.clave).where(
            Setting.clave.in_([row['clave'] for row in definitions]))).all())
        missing = [row for row in definitions if row['clave'] not in existing]
        if args.apply:
            seed_targets(session)
            session.commit()
        print(json.dumps({'aplicado': args.apply, 'claves_existentes_conservadas': sorted(existing),
                          'nuevos_objetivos': missing}, ensure_ascii=True), flush=True)
    engine.dispose()


if __name__ == '__main__':
    main()
