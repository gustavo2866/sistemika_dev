"""normalize cash pending primary key and sequence names

Revision ID: e1f194e4a6c2
Revises: c2bc21358ead
Create Date: 2026-11-28 12:57:01.756481

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e1f194e4a6c2'
down_revision: Union[str, Sequence[str], None] = 'c2bc21358ead'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_constraint
                WHERE conrelid='public.erp_cash_pendientes_input'::regclass
                  AND conname='cash_pendientes_input_pkey1' AND contype='p') THEN
                IF to_regclass('public.cash_pendientes_input_pkey') IS NOT NULL THEN
                    RAISE EXCEPTION 'El nombre de índice destino ya está ocupado';
                END IF;
                -- PostgreSQL también renombra el índice asociado a la PK.
                ALTER TABLE public.erp_cash_pendientes_input
                    RENAME CONSTRAINT cash_pendientes_input_pkey1 TO cash_pendientes_input_pkey;
            END IF;
            IF to_regclass('public.cash_pendientes_input_id_seq1') IS NOT NULL THEN
                IF to_regclass('public.cash_pendientes_input_id_seq') IS NOT NULL THEN
                    RAISE EXCEPTION 'El nombre de secuencia destino ya está ocupado';
                END IF;
                IF pg_get_serial_sequence('public.erp_cash_pendientes_input','id')
                    IS DISTINCT FROM 'public.cash_pendientes_input_id_seq1' THEN
                    RAISE EXCEPTION 'La secuencia a renombrar no pertenece al ID de pendientes';
                END IF;
                ALTER SEQUENCE public.cash_pendientes_input_id_seq1
                    RENAME TO cash_pendientes_input_id_seq;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint
                WHERE conrelid='public.erp_cash_pendientes_input'::regclass
                  AND conname='cash_pendientes_input_pkey' AND contype='p') THEN
                RAISE EXCEPTION 'No se encontró la PK esperada de pendientes';
            END IF;
            IF pg_get_serial_sequence('public.erp_cash_pendientes_input','id')
                IS DISTINCT FROM 'public.cash_pendientes_input_id_seq' THEN
                RAISE EXCEPTION 'La secuencia de pendientes no quedó con el nombre esperado';
            END IF;
        END;
        $$;
    """)


def downgrade() -> None:
    # Los nombres canónicos ya existían en producción antes de esta reparación.
    # No reintroducir el sufijo accidental de test ni modificar la numeración.
    pass
