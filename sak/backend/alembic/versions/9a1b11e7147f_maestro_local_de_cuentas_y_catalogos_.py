"""maestro local de cuentas y catalogos contables

Revision ID: 9a1b11e7147f
Revises: e1f194e4a6c2
Create Date: 2026-12-05 13:55:11.888313

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9a1b11e7147f'
down_revision: Union[str, Sequence[str], None] = 'e1f194e4a6c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    duplicates = bind.execute(sa.text(
        "SELECT nro_cuenta FROM erp_cuentas GROUP BY nro_cuenta HAVING count(*) > 1"
    )).scalars().all()
    if duplicates:
        raise RuntimeError(f"Resolver números de cuenta duplicados antes de migrar: {duplicates}")
    for table, constraint in (
        ("erp_rubros_contables", "uq_rubro_contable_nombre"),
        ("erp_fases_contables", "uq_fase_contable_nombre"),
        ("erp_analisis_contables", "uq_analisis_contable_nombre"),
        ("erp_subrubros_contables", None),
    ):
        columns = [
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("deleted_at", sa.DateTime()),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("nombre", sa.String(100), nullable=False),
            sa.Column("activo", sa.Boolean(), nullable=False, server_default=sa.true()),
        ]
        if constraint:
            columns.append(sa.UniqueConstraint("nombre", name=constraint))
        else:
            columns.extend([
                sa.Column("rubro_contable_id", sa.Integer(), sa.ForeignKey("erp_rubros_contables.id"), nullable=False),
                sa.UniqueConstraint("rubro_contable_id", "nombre", name="uq_subrubro_contable_nombre"),
                sa.UniqueConstraint("id", "rubro_contable_id", name="uq_subrubro_contable_padre"),
            ])
        op.create_table(table, *columns)
    op.create_index("ix_erp_subrubros_contables_rubro_contable_id", "erp_subrubros_contables", ["rubro_contable_id"])
    op.drop_constraint("uq_erp_cuentas_cod_cuenta", "erp_cuentas", type_="unique")
    op.alter_column("erp_cuentas", "cod_cuenta", nullable=True)
    op.alter_column("erp_cuentas", "rubro_id", nullable=True)
    op.create_unique_constraint("uq_erp_cuentas_nro_cuenta", "erp_cuentas", ["nro_cuenta"])
    for field, target in (
        ("rubro_contable_id", "erp_rubros_contables"),
        ("fase_id", "erp_fases_contables"), ("analisis_id", "erp_analisis_contables"),
    ):
        op.add_column("erp_cuentas", sa.Column(field, sa.Integer(), sa.ForeignKey(f"{target}.id")))
        op.create_index(f"ix_erp_cuentas_{field}", "erp_cuentas", [field])
    op.add_column("erp_cuentas", sa.Column("subrubro_contable_id", sa.Integer()))
    op.create_index("ix_erp_cuentas_subrubro_contable_id", "erp_cuentas", ["subrubro_contable_id"])
    op.create_foreign_key("fk_cuenta_subrubro_padre", "erp_cuentas", "erp_subrubros_contables",
        ["subrubro_contable_id", "rubro_contable_id"], ["id", "rubro_contable_id"])
    for name, typ in (
        ("tipo", sa.String(30)), ("moneda", sa.String(5)), ("es_resultado", sa.String(1)),
        ("nivel_1", sa.Integer()), ("nivel_2", sa.Integer()), ("nivel_3", sa.Integer()),
        ("prueba_acida_x_y", sa.String(1)), ("creado_en_erp", sa.DateTime()),
        ("ultima_sincronizacion_erp", sa.DateTime(timezone=True)), ("erp_origen", sa.JSON()),
    ):
        op.add_column("erp_cuentas", sa.Column(name, typ))
    op.add_column("erp_cuentas", sa.Column("estado_clasificacion", sa.String(20), nullable=False, server_default="PENDIENTE"))
    op.add_column("erp_cuentas", sa.Column("origen_alta", sa.String(20), nullable=False, server_default="MANUAL"))
    bind.execute(sa.text("UPDATE erp_cuentas SET estado_clasificacion='COMPLETA', origen_alta='LEGADO'"))
    op.create_index("ix_erp_cuentas_estado_clasificacion", "erp_cuentas", ["estado_clasificacion"])
    for name, expression in (
        ("ck_cuenta_subrubro_rubro", "subrubro_contable_id IS NULL OR rubro_contable_id IS NOT NULL"),
        ("ck_cuenta_clasificacion", "estado_clasificacion IN ('PENDIENTE', 'COMPLETA')"),
        ("ck_cuenta_origen", "origen_alta IN ('ERP_INICIAL', 'CSV', 'MANUAL', 'LEGADO')"),
        ("ck_cuenta_resultado", "es_resultado IS NULL OR es_resultado IN ('S', 'N')"),
        ("ck_cuenta_prueba_acida", "prueba_acida_x_y IS NULL OR prueba_acida_x_y IN ('X', 'Y')"),
    ):
        op.create_check_constraint(name, "erp_cuentas", expression)


def downgrade() -> None:
    bind = op.get_bind()
    incompatible = bind.execute(sa.text("""SELECT EXISTS (
        SELECT 1 FROM erp_cuentas WHERE cod_cuenta IS NULL OR rubro_id IS NULL
        UNION ALL SELECT 1 FROM erp_cuentas GROUP BY cod_cuenta HAVING count(*) > 1
    )""")).scalar()
    if incompatible:
        raise RuntimeError("El maestro contiene códigos repetidos o clasificaciones pendientes; no admite el esquema anterior.")
    for name in ("ck_cuenta_subrubro_rubro", "ck_cuenta_clasificacion", "ck_cuenta_origen", "ck_cuenta_resultado", "ck_cuenta_prueba_acida"):
        op.drop_constraint(name, "erp_cuentas", type_="check")
    op.drop_constraint("fk_cuenta_subrubro_padre", "erp_cuentas", type_="foreignkey")
    for field in ("rubro_contable_id", "subrubro_contable_id", "fase_id", "analisis_id", "estado_clasificacion"):
        op.drop_index(f"ix_erp_cuentas_{field}", table_name="erp_cuentas")
    for field in ("rubro_contable_id", "subrubro_contable_id", "fase_id", "analisis_id", "tipo", "moneda", "es_resultado", "nivel_1", "nivel_2", "nivel_3", "prueba_acida_x_y", "creado_en_erp", "ultima_sincronizacion_erp", "erp_origen", "estado_clasificacion", "origen_alta"):
        op.drop_column("erp_cuentas", field)
    op.drop_constraint("uq_erp_cuentas_nro_cuenta", "erp_cuentas", type_="unique")
    op.alter_column("erp_cuentas", "cod_cuenta", nullable=False)
    op.alter_column("erp_cuentas", "rubro_id", nullable=False)
    op.create_unique_constraint("uq_erp_cuentas_cod_cuenta", "erp_cuentas", ["cod_cuenta"])
    for table in ("erp_subrubros_contables", "erp_analisis_contables", "erp_fases_contables", "erp_rubros_contables"):
        op.drop_table(table)
