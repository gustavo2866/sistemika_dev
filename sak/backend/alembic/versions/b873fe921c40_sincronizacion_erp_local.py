"""Sincronización desde CSV, referencias locales Cash y ejecución persistida."""
from alembic import op
import sqlalchemy as sa

revision = "b873fe921c40"
down_revision = "9f144e1d4bea"
branch_labels = depends_on = None


def stamps():
    return [sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("deleted_at", sa.DateTime()), sa.Column("version", sa.Integer(), nullable=False)]


def upgrade():
    for table, field, target in (("erp_cash_diarios", "libro_diario_id", "erp_libro_diario"),
                                  ("erp_cash_saldos", "libro_mayor_id", "erp_libro_mayor")):
        op.alter_column(table, "source_id", existing_type=sa.BigInteger(), nullable=True)
        op.add_column(table, sa.Column(field, sa.BigInteger(), nullable=True))
        op.create_foreign_key(f"fk_{table}_{field}", table, target, [field], ["id"], ondelete="SET NULL")
        op.create_index(f"ix_{table}_{field}", table, [field], unique=True)
        # source_id es único en el libro: solo enlazar una correspondencia real.
        op.execute(sa.text(f"UPDATE {table} c SET {field}=l.id FROM {target} l "
                           "WHERE c.source_id IS NOT NULL AND c.source_id=l.source_id "
                           "AND NOT EXISTS (SELECT 1 FROM erp_cash_periodos p WHERE p.deleted_at IS NULL "
                           "AND p.estado='CERRADO' AND EXTRACT(YEAR FROM p.fecha_periodo)=c.periodo_anio "
                           "AND EXTRACT(MONTH FROM p.fecha_periodo)=c.periodo_mes)"))
    op.create_table("erp_sync_archivos", *stamps(),
        sa.Column("empresa_id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column("actualizar_pendientes", sa.Boolean(), nullable=False),
        sa.Column("nombre_diario", sa.String(), nullable=False),
        sa.Column("diario", sa.LargeBinary(), nullable=False),
        sa.Column("nombre_pendientes", sa.String()), sa.Column("pendientes", sa.LargeBinary()))
    op.create_index("ix_erp_sync_archivos_empresa_id", "erp_sync_archivos", ["empresa_id"])
    op.create_table("erp_sincronizaciones", *stamps(),
        sa.Column("exclusividad", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column("periodo_desde", sa.Date(), nullable=False),
        sa.Column("periodo_hasta", sa.Date(), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False), sa.Column("etapa", sa.String(80), nullable=False),
        sa.Column("configuracion", sa.JSON(), nullable=False), sa.Column("resultado", sa.JSON(), nullable=False),
        sa.Column("error", sa.String()), sa.Column("worker_token", sa.String()),
        sa.Column("lease_hasta", sa.DateTime(timezone=True)))
    op.create_index("uq_erp_sync_en_curso", "erp_sincronizaciones", ["exclusividad"], unique=True,
                    postgresql_where=sa.text("estado IN ('PENDIENTE','EJECUTANDO','ERROR')"))


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT EXISTS(SELECT 1 FROM erp_sincronizaciones) OR "
        "EXISTS(SELECT 1 FROM erp_sync_archivos) OR EXISTS(SELECT 1 FROM erp_cash_diarios WHERE source_id IS NULL) OR "
        "EXISTS(SELECT 1 FROM erp_cash_saldos WHERE source_id IS NULL)")).scalar():
        raise RuntimeError("Hay sincronizaciones o derivados locales: no se puede volver al esquema externo")
    op.drop_table("erp_sincronizaciones")
    op.drop_table("erp_sync_archivos")
    for table, field in (("erp_cash_diarios", "libro_diario_id"), ("erp_cash_saldos", "libro_mayor_id")):
        op.drop_index(f"ix_{table}_{field}", table_name=table)
        op.drop_constraint(f"fk_{table}_{field}", table, type_="foreignkey")
        op.drop_column(table, field)
        op.alter_column(table, "source_id", existing_type=sa.BigInteger(), nullable=False)
