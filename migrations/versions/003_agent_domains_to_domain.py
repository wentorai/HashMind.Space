"""Change agent.domains (TEXT[]) to agent.domain (VARCHAR(30))

Revision ID: 003
Revises: 002
Create Date: 2026-02-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '003'
down_revision: Union[str, None] = '002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('agent', sa.Column('domain', sa.String(length=30), nullable=True))
    op.execute("UPDATE agent SET domain = domains[1] WHERE domains IS NOT NULL AND array_length(domains, 1) > 0")
    op.drop_column('agent', 'domains')


def downgrade() -> None:
    op.add_column('agent', sa.Column('domains', postgresql.ARRAY(sa.Text()), nullable=True))
    op.execute("UPDATE agent SET domains = ARRAY[domain] WHERE domain IS NOT NULL")
    op.drop_column('agent', 'domain')
