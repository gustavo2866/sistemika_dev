"""add cash period dollar rate

Revision ID: bcdae8300619
Revises: a65cea8b6191
Create Date: 2026-11-20 14:55:06.801676

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bcdae8300619'
down_revision: Union[str, Sequence[str], None] = 'a65cea8b6191'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("erp_cash_periodos", sa.Column("cotizacion_dolar", sa.Numeric(18, 6), nullable=True))
    op.create_check_constraint("ck_erp_cash_periodos_cotizacion_dolar_positive", "erp_cash_periodos", "cotizacion_dolar IS NULL OR cotizacion_dolar > 0")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("ck_erp_cash_periodos_cotizacion_dolar_positive", "erp_cash_periodos", type_="check")
    op.drop_column("erp_cash_periodos", "cotizacion_dolar")
