"""Add width and height columns to cards and notes

Revision ID: 015
Revises: 014
Create Date: 2026-12-10

"""

import sqlalchemy as sa
from alembic import op

revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cards", sa.Column("width", sa.Float(), nullable=True))
    op.add_column("cards", sa.Column("height", sa.Float(), nullable=True))
    op.add_column("notes", sa.Column("width", sa.Float(), nullable=True))
    op.add_column("notes", sa.Column("height", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("notes", "height")
    op.drop_column("notes", "width")
    op.drop_column("cards", "height")
    op.drop_column("cards", "width")
