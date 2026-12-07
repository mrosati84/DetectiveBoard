"""Rename users.email column to username

Revision ID: 013
Revises: 012
Create Date: 2026-12-07

"""

from alembic import op

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "email", new_column_name="username")
    op.execute(
        "ALTER TABLE users RENAME CONSTRAINT users_email_key TO users_username_key"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE users RENAME CONSTRAINT users_username_key TO users_email_key"
    )
    op.alter_column("users", "username", new_column_name="email")
