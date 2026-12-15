"""Persist assets, immutable assessments, findings, audit and comparisons.

Frozen schema: future ORM changes must not alter this historical migration.
"""
from alembic import op
import sqlalchemy as sa
revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def identity():
    return [sa.Column('id', sa.Uuid(), primary_key=True), sa.Column('project_id', sa.Uuid(), sa.ForeignKey('projects.id'), nullable=False)]


def text(name, kind=sa.Text()):
    return sa.Column(name, kind, nullable=False)


def timestamp(name):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade():
    op.create_table('assets', *identity(), text('url', sa.String(2048)), text('name', sa.String(100)), text('criticality', sa.Integer()), text('approved', sa.Boolean()), text('exclusions', sa.JSON()), sa.UniqueConstraint('project_id', 'url'))
    op.create_table('assessments', *identity(), timestamp('created_at'), text('source', sa.String(100)), text('synthetic', sa.Boolean()), text('status', sa.String(32)), text('content_hash', sa.String(64)), text('snapshot', sa.JSON()), text('observation_count', sa.Integer()))
    op.create_table('findings', *identity(), sa.Column('asset_id', sa.Uuid(), sa.ForeignKey('assets.id'), nullable=False), sa.Column('assessment_id', sa.Uuid(), sa.ForeignKey('assessments.id'), nullable=False), text('fingerprint', sa.String(64)), text('endpoint'), text('check_id', sa.String(100)), text('title'), text('description'), text('evidence'), text('solution'), text('severity', sa.String(20)), text('confidence', sa.Float()), text('status', sa.String(32)), text('owner', sa.String(100)), text('note'), timestamp('first_seen'), timestamp('last_seen'), sa.UniqueConstraint('project_id', 'fingerprint'))
    op.create_table('audit_events', *identity(), timestamp('created_at'), text('action', sa.String(100)), text('detail'))
    op.create_table('comparisons', *identity(), sa.Column('previous_id', sa.Uuid(), sa.ForeignKey('assessments.id'), nullable=False), sa.Column('current_id', sa.Uuid(), sa.ForeignKey('assessments.id'), nullable=False), timestamp('created_at'), text('result', sa.JSON()))
    for name in ('assets', 'assessments', 'findings', 'audit_events', 'comparisons'):
        op.create_index(f'ix_{name}_project_id', name, ['project_id'])
    op.create_index('ix_findings_asset_id', 'findings', ['asset_id'])


def downgrade():
    for name in ('comparisons', 'audit_events', 'findings', 'assessments', 'assets'):
        op.drop_table(name)
