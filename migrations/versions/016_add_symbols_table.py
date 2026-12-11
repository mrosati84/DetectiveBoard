"""Add symbols table for hand-drawn board annotations

Revision ID: 016
Revises: 015
Create Date: 2026-12-11

"""

import sqlalchemy as sa
from alembic import op

revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "symbols",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "board_id",
            sa.Integer(),
            sa.ForeignKey("boards.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("symbol_type", sa.Text(), nullable=False),
        sa.Column(
            "color",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'#d9412e'"),
        ),
        sa.Column(
            "pos_x",
            sa.Float(),
            nullable=False,
            server_default=sa.text("100"),
        ),
        sa.Column(
            "pos_y",
            sa.Float(),
            nullable=False,
            server_default=sa.text("100"),
        ),
        sa.Column("width", sa.Float(), nullable=True),
        sa.Column("height", sa.Float(), nullable=True),
        sa.Column(
            "rotation",
            sa.Float(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "z_index",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.create_index("ix_symbols_board_id", "symbols", ["board_id"])


def downgrade() -> None:
    op.drop_index("ix_symbols_board_id", table_name="symbols")
    op.drop_table("symbols")
