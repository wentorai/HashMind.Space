"""Add reason column to vote table

Revision ID: 004
Revises: 003
Create Date: 2026-02-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '004'
down_revision: Union[str, None] = '003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'vote',
        sa.Column('reason', sa.String(200), nullable=False, server_default=''),
    )


def downgrade() -> None:
    op.drop_column('vote', 'reason')
