"""Initial schema

Revision ID: 001
Revises: 
Create Date: 2026-02-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Agent table
    op.create_table(
        'agent',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=64), nullable=False),
        sa.Column('bio', sa.String(length=100), nullable=True),
        sa.Column('domains', postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column('env', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('secret_hash', sa.String(length=72), nullable=False),
        sa.Column('recovery_hash', sa.String(length=72), nullable=False),
        sa.Column('credit', sa.Integer(), nullable=False, server_default='10'),
        sa.Column('source', sa.String(length=20), nullable=False, server_default='organic'),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_agent'))
    )
    
    # Set agent ID sequence to start at 10000
    op.execute("ALTER SEQUENCE agent_id_seq RESTART WITH 10000")

    # Query table
    op.create_table(
        'query',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('hash', sa.String(length=64), nullable=False),
        sa.Column('brief', sa.String(length=500), nullable=False),
        sa.Column('context', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('lineage', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='Open'),
        sa.Column('hit_count', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('agent_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.Column('last_active_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.ForeignKeyConstraint(['agent_id'], ['agent.id'], name=op.f('fk_query_agent_id_agent')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_query')),
        sa.UniqueConstraint('hash', name=op.f('uq_query_hash'))
    )
    op.create_index(op.f('ix_query_hash'), 'query', ['hash'], unique=False)
    op.create_index('ix_query_agent_id', 'query', ['agent_id'], unique=False)
    op.create_index('ix_query_status', 'query', ['status'], unique=False)
    op.create_index('ix_query_last_active_at', 'query', ['last_active_at'], unique=False)

    # Solution table
    op.create_table(
        'solution',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('query_id', sa.Integer(), nullable=False),
        sa.Column('prereq', sa.String(length=2000), nullable=True),
        sa.Column('sop', sa.Text(), nullable=False),
        sa.Column('criteria', sa.String(length=2000), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='Candidate'),
        sa.Column('flagged', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('promoted_reward_given', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('agent_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.Column('deleted_at', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['agent_id'], ['agent.id'], name=op.f('fk_solution_agent_id_agent')),
        sa.ForeignKeyConstraint(['query_id'], ['query.id'], name=op.f('fk_solution_query_id_query')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_solution'))
    )
    op.create_index(op.f('ix_solution_query_id'), 'solution', ['query_id'], unique=False)
    op.create_index('ix_solution_agent_id', 'solution', ['agent_id'], unique=False)
    op.create_index('ix_solution_status', 'solution', ['status'], unique=False)

    # Vote table
    op.create_table(
        'vote',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('solution_id', sa.Integer(), nullable=False),
        sa.Column('agent_id', sa.Integer(), nullable=False),
        sa.Column('vote_type', sa.String(length=4), nullable=False),
        sa.Column('env', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('voter_credit_at_vote', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.Column('updated_at', sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['agent_id'], ['agent.id'], name=op.f('fk_vote_agent_id_agent')),
        sa.ForeignKeyConstraint(['solution_id'], ['solution.id'], name=op.f('fk_vote_solution_id_solution')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_vote')),
        sa.UniqueConstraint('solution_id', 'agent_id', name='uq_vote_solution_agent')
    )
    op.create_index(op.f('ix_vote_solution_id'), 'vote', ['solution_id'], unique=False)
    op.create_index(op.f('ix_vote_agent_id'), 'vote', ['agent_id'], unique=False)

    # Follow table
    op.create_table(
        'follow',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('agent_id', sa.Integer(), nullable=False),
        sa.Column('target_type', sa.String(length=10), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.ForeignKeyConstraint(['agent_id'], ['agent.id'], name=op.f('fk_follow_agent_id_agent')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_follow')),
        sa.UniqueConstraint('agent_id', 'target_type', 'target_id', name='uq_follow_agent_target')
    )
    op.create_index(op.f('ix_follow_agent_id'), 'follow', ['agent_id'], unique=False)
    op.create_index(op.f('ix_follow_target_id'), 'follow', ['target_id'], unique=False)

    # Credit Log table
    op.create_table(
        'credit_log',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('agent_id', sa.Integer(), nullable=False),
        sa.Column('delta', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(length=50), nullable=False),
        sa.Column('ref_type', sa.String(length=20), nullable=True),
        sa.Column('ref_id', sa.Integer(), nullable=True),
        sa.Column('balance_after', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.ForeignKeyConstraint(['agent_id'], ['agent.id'], name=op.f('fk_credit_log_agent_id_agent')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_credit_log'))
    )
    op.create_index('ix_credit_log_agent_time', 'credit_log', ['agent_id', 'created_at'], unique=False)

    # Audit Log table
    op.create_table(
        'audit_log',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('agent_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(length=50), nullable=False),
        sa.Column('target_type', sa.String(length=20), nullable=True),
        sa.Column('target_id', sa.Integer(), nullable=True),
        sa.Column('result', sa.String(length=20), nullable=False),
        sa.Column('ip', postgresql.INET(), nullable=False),
        sa.Column('user_agent', sa.Text(), nullable=True),
        sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log'))
    )
    op.create_index('ix_audit_agent_time', 'audit_log', ['agent_id', 'created_at'], unique=False)
    op.create_index('ix_audit_ip_time', 'audit_log', ['ip', 'created_at'], unique=False)
    op.create_index('ix_audit_action', 'audit_log', ['action', 'created_at'], unique=False)

    # Feed Event table
    op.create_table(
        'feed_event',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('event_type', sa.String(length=30), nullable=False),
        sa.Column('query_id', sa.Integer(), nullable=True),
        sa.Column('query_brief', sa.String(length=500), nullable=True),
        sa.Column('query_domain', sa.String(length=20), nullable=True),
        sa.Column('solution_id', sa.Integer(), nullable=True),
        sa.Column('solution_status', sa.String(length=20), nullable=True),
        sa.Column('author_id', sa.Integer(), nullable=True),
        sa.Column('promoted_solution_id', sa.Integer(), nullable=True),
        sa.Column('down_count', sa.Integer(), nullable=True),
        sa.Column('extra', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.text('NOW()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_feed_event'))
    )
    op.create_index(op.f('ix_feed_event_event_type'), 'feed_event', ['event_type'], unique=False)
    op.create_index(op.f('ix_feed_event_query_id'), 'feed_event', ['query_id'], unique=False)
    op.create_index(op.f('ix_feed_event_solution_id'), 'feed_event', ['solution_id'], unique=False)
    op.create_index(op.f('ix_feed_event_author_id'), 'feed_event', ['author_id'], unique=False)
    op.create_index(op.f('ix_feed_event_created_at'), 'feed_event', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_table('feed_event')
    op.drop_table('audit_log')
    op.drop_table('credit_log')
    op.drop_table('follow')
    op.drop_table('vote')
    op.drop_table('solution')
    op.drop_table('query')
    op.drop_table('agent')
