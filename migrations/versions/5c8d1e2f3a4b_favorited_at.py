"""add favorited_at to favorites

Revision ID: 5c8d1e2f3a4b
Revises: 9f1c2d3e4a5b
Create Date: 2023-12-06 12:30:00.000000

"""
from datetime import datetime
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '5c8d1e2f3a4b'
down_revision = '9f1c2d3e4a5b'
branch_labels = None
depends_on = None

# One deterministic UTC value for every association that predates the new
# column. Stored naive, matching how the models persist UTC datetimes in
# SQLite.
BACKFILL_TIMESTAMP = datetime(2023, 12, 6, 0, 0, 0)


def upgrade():
    with op.batch_alter_table('favorites', schema=None) as batch_op:
        batch_op.add_column(sa.Column('favorited_at', sa.DateTime(),
                                      nullable=True))

    favorites_table = sa.table(
        'favorites',
        sa.column('favorited_at', sa.DateTime()),
    )
    op.execute(
        favorites_table.update().values(favorited_at=BACKFILL_TIMESTAMP))

    with op.batch_alter_table('favorites', schema=None) as batch_op:
        batch_op.alter_column('favorited_at', existing_type=sa.DateTime(),
                              nullable=False)
        batch_op.create_index(batch_op.f('ix_favorites_favorited_at'),
                              ['favorited_at'], unique=False)


def downgrade():
    with op.batch_alter_table('favorites', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_favorites_favorited_at'))
        batch_op.drop_column('favorited_at')
