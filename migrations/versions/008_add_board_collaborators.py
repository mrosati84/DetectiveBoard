"""Add board_collaborators table

Revision ID: 008
Revises: 007
Create Date: 2026-12-04

"""
from alembic import op

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS board_collaborators (
            id SERIAL PRIMARY KEY,
            board_id INTEGER NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_board_collaborators_board_user UNIQUE (board_id, user_id)
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_board_collaborators_board_id
        ON board_collaborators (board_id)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_board_collaborators_user_id
        ON board_collaborators (user_id)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS board_collaborators")
