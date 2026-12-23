"""serp snapshots and rank tracker

Revision ID: 12035e16f541
Revises: 8c75dddbf96f
Create Date: 2026-12-23 16:57:56.712943
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '12035e16f541'
down_revision = '8c75dddbf96f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # serp_snapshots, rank_keywords, rank_checks (SerpApi results + rank tracker)
    op.create_table('rank_keywords',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('client_id', sa.String(length=32), nullable=True),
    sa.Column('domain', sa.String(length=255), nullable=False),
    sa.Column('keyword', sa.String(length=300), nullable=False),
    sa.Column('target_url', sa.String(length=1000), nullable=True),
    sa.Column('location', sa.String(length=200), nullable=True),
    sa.Column('gl', sa.String(length=8), nullable=False),
    sa.Column('hl', sa.String(length=8), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('interval_days', sa.Integer(), nullable=False),
    sa.Column('next_check_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_position', sa.Integer(), nullable=True),
    sa.Column('previous_position', sa.Integer(), nullable=True),
    sa.Column('last_url', sa.String(length=2000), nullable=True),
    sa.Column('created_by', sa.String(length=32), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['client_id'], ['clients.id'], name=op.f('fk_rank_keywords_client_id_clients'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_rank_keywords_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_rank_keywords_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rank_keywords')),
    sa.UniqueConstraint('workspace_id', 'domain', 'keyword', 'location', 'gl', name='uq_rank_keywords_scope', postgresql_nulls_not_distinct=True)
    )
    op.create_index(op.f('ix_rank_keywords_client_id'), 'rank_keywords', ['client_id'], unique=False)
    op.create_index('ix_rank_keywords_due', 'rank_keywords', ['active', 'next_check_at'], unique=False)
    op.create_index(op.f('ix_rank_keywords_workspace_id'), 'rank_keywords', ['workspace_id'], unique=False)
    op.create_table('serp_snapshots',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('investigation_id', sa.String(length=32), nullable=True),
    sa.Column('agent_key', sa.String(length=40), nullable=True),
    sa.Column('query', sa.String(length=500), nullable=False),
    sa.Column('gl', sa.String(length=8), nullable=False),
    sa.Column('hl', sa.String(length=8), nullable=False),
    sa.Column('location', sa.String(length=200), nullable=True),
    sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('cached', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['investigation_id'], ['investigations.id'], name=op.f('fk_serp_snapshots_investigation_id_investigations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_serp_snapshots_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_serp_snapshots'))
    )
    op.create_index(op.f('ix_serp_snapshots_investigation_id'), 'serp_snapshots', ['investigation_id'], unique=False)
    op.create_index(op.f('ix_serp_snapshots_workspace_id'), 'serp_snapshots', ['workspace_id'], unique=False)
    op.create_index('ix_serp_snapshots_ws_created', 'serp_snapshots', ['workspace_id', 'created_at'], unique=False)
    op.create_table('rank_checks',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('keyword_id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('position', sa.Integer(), nullable=True),
    sa.Column('url', sa.String(length=2000), nullable=True),
    sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('location', sa.String(length=200), nullable=True),
    sa.Column('gl', sa.String(length=8), nullable=False),
    sa.Column('hl', sa.String(length=8), nullable=False),
    sa.Column('snapshot_id', sa.String(length=32), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['keyword_id'], ['rank_keywords.id'], name=op.f('fk_rank_checks_keyword_id_rank_keywords'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['snapshot_id'], ['serp_snapshots.id'], name=op.f('fk_rank_checks_snapshot_id_serp_snapshots'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rank_checks'))
    )
    op.create_index(op.f('ix_rank_checks_keyword_id'), 'rank_checks', ['keyword_id'], unique=False)
    op.create_index('ix_rank_checks_kw_checked', 'rank_checks', ['keyword_id', 'checked_at'], unique=False)
    op.create_index(op.f('ix_rank_checks_workspace_id'), 'rank_checks', ['workspace_id'], unique=False)


def downgrade() -> None:
    # serp_snapshots, rank_keywords, rank_checks (SerpApi results + rank tracker)
    op.drop_index(op.f('ix_rank_checks_workspace_id'), table_name='rank_checks')
    op.drop_index('ix_rank_checks_kw_checked', table_name='rank_checks')
    op.drop_index(op.f('ix_rank_checks_keyword_id'), table_name='rank_checks')
    op.drop_table('rank_checks')
    op.drop_index('ix_serp_snapshots_ws_created', table_name='serp_snapshots')
    op.drop_index(op.f('ix_serp_snapshots_workspace_id'), table_name='serp_snapshots')
    op.drop_index(op.f('ix_serp_snapshots_investigation_id'), table_name='serp_snapshots')
    op.drop_table('serp_snapshots')
    op.drop_index(op.f('ix_rank_keywords_workspace_id'), table_name='rank_keywords')
    op.drop_index('ix_rank_keywords_due', table_name='rank_keywords')
    op.drop_index(op.f('ix_rank_keywords_client_id'), table_name='rank_keywords')
    op.drop_table('rank_keywords')
