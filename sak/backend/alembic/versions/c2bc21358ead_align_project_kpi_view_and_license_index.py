"""align project KPI view and license index

Revision ID: c2bc21358ead
Revises: 06b0df558156
Create Date: 2026-11-28 12:44:20.546436

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c2bc21358ead'
down_revision: Union[str, Sequence[str], None] = '06b0df558156'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE VIEW public.vw_kpis_proyectos_po_orders AS
        SELECT o.id AS nro_orden,
            o.tipo_solicitud_id,
            p.id AS proyecto_id,
            o.oportunidad_id,
            log_emision.fecha_registro AS fecha_emision,
            os.nombre AS estado,
            CASE
                WHEN o.tipo_solicitud_id = 7 THEN 'mo_propia'::text
                WHEN o.tipo_solicitud_id = ANY (ARRAY[3, 5, 6]) THEN 'mo_terceros'::text
                WHEN o.tipo_solicitud_id = ANY (ARRAY[1, 2, 4]) THEN 'materiales'::text
                ELSE 'otros'::text
            END AS concepto_proyecto,
            o.total AS importe
        FROM public.po_orders o
        JOIN public.po_order_status_log log_emision
            ON o.id = log_emision.order_id AND log_emision.status_nuevo_id = 3
        JOIN public.po_order_status os ON o.order_status_id = os.id
        JOIN public.proyectos p ON o.oportunidad_id = p.oportunidad_id
        WHERE o.oportunidad_id IS NOT NULL AND p.oportunidad_id IS NOT NULL
            AND log_emision.fecha_registro IS NOT NULL
            AND o.deleted_at IS NULL AND p.deleted_at IS NULL
    """)
    op.execute("""CREATE INDEX IF NOT EXISTS ix_partes_diario_detalles_nomina_licencia_id
        ON public.partes_diario_detalles USING btree (nomina_licencia_id)""")


def downgrade() -> None:
    # La vista ya estaba corregida en test y el índice ya existía en producción.
    # No deshacer objetos correctos que preceden a esta reconciliación.
    pass
