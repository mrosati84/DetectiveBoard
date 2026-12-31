"""Make cards.title nullable to support image-only photo cards

Revision ID: 017
Revises: 016
Create Date: 2026-12-31

"""

import sqlalchemy as sa
from alembic import op

revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("cards", "title", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE cards SET title = '' WHERE title IS NULL")
    op.alter_column("cards", "title", existing_type=sa.Text(), nullable=False)
