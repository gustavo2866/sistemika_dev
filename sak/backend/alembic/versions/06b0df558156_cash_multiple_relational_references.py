"""cash multiple relational references

Revision ID: 06b0df558156
Revises: bcdae8300619
Create Date: 2026-11-28 07:33:13.678382

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '06b0df558156'
down_revision: Union[str, Sequence[str], None] = 'bcdae8300619'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "erp_cash_cuenta_referencias",
        sa.Column("cuenta_cash_id", sa.Integer(), sa.ForeignKey("erp_cash_cuentas.id"), primary_key=True),
        sa.Column("cuenta_cash_referencia_id", sa.Integer(), sa.ForeignKey("erp_cash_cuentas.id"), primary_key=True),
    )
    op.create_index("ix_erp_cash_cuenta_referencias_cuenta_cash_referencia_id",
        "erp_cash_cuenta_referencias", ["cuenta_cash_referencia_id"])
    op.execute("""INSERT INTO erp_cash_cuenta_referencias (cuenta_cash_id, cuenta_cash_referencia_id)
        SELECT id, cuenta_cash_referencia_id FROM erp_cash_cuentas WHERE cuenta_cash_referencia_id IS NOT NULL""")
    # No se modifican porcentajes, importes ni la referencia singular legacy.


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text("""SELECT cuenta_cash_id FROM erp_cash_cuenta_referencias
        GROUP BY cuenta_cash_id HAVING count(*) > 1 LIMIT 1""")).first():
        raise RuntimeError("No se puede revertir: existen cuentas con múltiples referencias Cash")
    op.execute("""UPDATE erp_cash_cuentas SET cuenta_cash_referencia_id = (
        SELECT r.cuenta_cash_referencia_id FROM erp_cash_cuenta_referencias r
        WHERE r.cuenta_cash_id = erp_cash_cuentas.id)
        WHERE id IN (SELECT cuenta_cash_id FROM erp_cash_cuenta_referencias)""")
    op.drop_table("erp_cash_cuenta_referencias")
