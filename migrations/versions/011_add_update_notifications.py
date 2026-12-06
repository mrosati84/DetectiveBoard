"""Add update_slug to notifications and broadcasted_updates table

Revision ID: 011
Revises: 010
Create Date: 2026-12-06

"""

from alembic import op

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE notifications ADD COLUMN IF NOT EXISTS update_slug TEXT
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS broadcasted_updates (
            slug TEXT PRIMARY KEY,
            broadcasted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS broadcasted_updates")
    op.execute("ALTER TABLE notifications DROP COLUMN IF EXISTS update_slug")
