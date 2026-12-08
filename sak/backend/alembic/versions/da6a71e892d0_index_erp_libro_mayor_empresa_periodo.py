"""Index Mayor by company and period for monthly ERP processing."""
from alembic import op

revision = "da6a71e892d0"
down_revision = "b873fe921c40"
branch_labels = depends_on = None


def upgrade():
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_index("idx_erp_libro_mayor_empresa_periodo", "erp_libro_mayor",
                    ["empresa_id", "periodo_anio", "periodo_mes"], unique=False)


def downgrade():
    op.drop_index("idx_erp_libro_mayor_empresa_periodo", table_name="erp_libro_mayor")
