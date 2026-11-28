"""add cash pendientes cost center

Revision ID: a65cea8b6191
Revises: 699f251847ed
Create Date: 2026-11-20 12:53:58.651277

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a65cea8b6191'
down_revision: Union[str, Sequence[str], None] = '699f251847ed'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("erp_cash_pendientes_input", sa.Column("ccosto_raw", sa.String(length=50), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("erp_cash_pendientes_input", "ccosto_raw")
