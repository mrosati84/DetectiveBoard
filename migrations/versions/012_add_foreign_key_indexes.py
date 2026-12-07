"""Add foreign key indexes on boards.user_id, cards.board_id, and notes.board_id

Revision ID: 012
Revises: 011
Create Date: 2026-12-07

"""

from alembic import op

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_boards_user_id
        ON boards (user_id)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_cards_board_id
        ON cards (board_id)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_notes_board_id
        ON notes (board_id)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_notes_board_id")
    op.execute("DROP INDEX IF EXISTS ix_cards_board_id")
    op.execute("DROP INDEX IF EXISTS ix_boards_user_id")
