"""actualizacion erp local desde csv

Revision ID: 9f144e1d4bea
Revises: 9a1b11e7147f
Create Date: 2026-12-06 07:44:22.226543

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9f144e1d4bea'
down_revision: Union[str, Sequence[str], None] = '9a1b11e7147f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("erp_libro_diario", "erp_libro_mayor"):
        op.alter_column(table, "source_id", existing_type=sa.BigInteger(), nullable=True)
    op.drop_constraint("ck_cuenta_clasificacion", "erp_cuentas", type_="check")
    op.create_check_constraint("ck_cuenta_clasificacion", "erp_cuentas",
        "estado_clasificacion IN ('PENDIENTE', 'PENDIENTE_REACTIVADA', 'COMPLETA')")
    stamps = lambda: [sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime()), sa.Column("version", sa.Integer(), nullable=False)]
    op.create_table("erp_actualizaciones", *stamps(),
        sa.Column("empresa_id", sa.Integer(), nullable=False),
        sa.Column("periodo_desde", sa.Date(), nullable=False),
        sa.Column("periodo_hasta", sa.Date(), nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False),
        sa.Column("archivo_origen", sa.String()), sa.Column("archivo_conservado", sa.String()),
        sa.Column("archivo_sha256", sa.String(64)), sa.Column("resultado", sa.JSON(), nullable=False))
    op.create_index("ix_erp_actualizaciones_empresa_id", "erp_actualizaciones", ["empresa_id"])
    op.create_index("uq_erp_actualizacion_activa", "erp_actualizaciones", ["empresa_id"], unique=True,
                    postgresql_where=sa.text("estado = 'EJECUTANDO'"))
    op.create_table("erp_actualizaciones_periodos", *stamps(),
        sa.Column("empresa_id", sa.Integer(), nullable=False),
        sa.Column("fecha_periodo", sa.Date(), nullable=False),
        sa.Column("mayor_vigente", sa.Boolean(), nullable=False),
        sa.Column("ejecucion_id", sa.Integer(), sa.ForeignKey("erp_actualizaciones.id"), nullable=False),
        sa.UniqueConstraint("empresa_id", "fecha_periodo", name="uq_erp_actualizacion_periodo"))
    op.create_index("ix_erp_actualizaciones_periodos_empresa_id", "erp_actualizaciones_periodos", ["empresa_id"])
    op.create_index("ix_erp_actualizaciones_periodos_fecha_periodo", "erp_actualizaciones_periodos", ["fecha_periodo"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM erp_actualizaciones) OR EXISTS "
        "(SELECT 1 FROM erp_cuentas WHERE estado_clasificacion='PENDIENTE_REACTIVADA') OR EXISTS "
        "(SELECT 1 FROM erp_libro_diario WHERE source_id IS NULL) OR EXISTS "
        "(SELECT 1 FROM erp_libro_mayor WHERE source_id IS NULL)")).scalar():
        raise RuntimeError("Hay actualizaciones locales; el esquema anterior no puede representarlas")
    op.drop_table("erp_actualizaciones_periodos")
    op.drop_table("erp_actualizaciones")
    op.drop_constraint("ck_cuenta_clasificacion", "erp_cuentas", type_="check")
    op.create_check_constraint("ck_cuenta_clasificacion", "erp_cuentas", "estado_clasificacion IN ('PENDIENTE', 'COMPLETA')")
    for table in ("erp_libro_diario", "erp_libro_mayor"):
        op.alter_column(table, "source_id", existing_type=sa.BigInteger(), nullable=False)
