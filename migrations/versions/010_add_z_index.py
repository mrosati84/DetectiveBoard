"""Add z_index column to cards and notes

Revision ID: 010
Revises: 009
Create Date: 2026-12-06

"""

from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE cards ADD COLUMN IF NOT EXISTS z_index INTEGER NOT NULL DEFAULT 0
        """
    )
    op.execute(
        """
        ALTER TABLE notes ADD COLUMN IF NOT EXISTS z_index INTEGER NOT NULL DEFAULT 0
        """
    )
    # Backfill existing rows so notes start below cards (matching previous CSS layering)
    # and every existing item on a board has a deterministic positive z_index.
    op.execute(
        """
        WITH note_ranks AS (
            SELECT id, ROW_NUMBER() OVER (PARTITION BY board_id ORDER BY id) AS rn
            FROM notes
        )
        UPDATE notes
        SET z_index = note_ranks.rn
        FROM note_ranks
        WHERE notes.id = note_ranks.id AND notes.z_index = 0
        """
    )
    op.execute(
        """
        WITH note_counts AS (
            SELECT board_id, COUNT(*) AS cnt
            FROM notes
            GROUP BY board_id
        ),
        card_ranks AS (
            SELECT c.id,
                   COALESCE(nc.cnt, 0) + ROW_NUMBER() OVER (PARTITION BY c.board_id ORDER BY c.id) AS rn
            FROM cards c
            LEFT JOIN note_counts nc ON nc.board_id IS NOT DISTINCT FROM c.board_id
        )
        UPDATE cards
        SET z_index = card_ranks.rn
        FROM card_ranks
        WHERE cards.id = card_ranks.id AND cards.z_index = 0
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE cards DROP COLUMN IF EXISTS z_index")
    op.execute("ALTER TABLE notes DROP COLUMN IF EXISTS z_index")
