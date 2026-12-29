"""Add sync_state table (poll/feed cursor)

The SyncState model (app/models/sync_state.py) existed with no migration
creating its table, so `flask sync run/status` failed with
`relation "sync_state" does not exist`. This creates it to match the model.

Revision ID: b1c2d3e4f5a6
Revises: a3f9e2b71c04
Create Date: 2026-12-14 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b1c2d3e4f5a6'
down_revision = 'a3f9e2b71c04'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'sync_state',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('provider_guid', sa.String(length=36), nullable=False),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_sync_cursor', sa.String(length=255), nullable=True),
        sa.Column('requests_synced', sa.Integer(), nullable=False,
                  server_default='0'),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_guid'),
    )


def downgrade():
    op.drop_table('sync_state')
