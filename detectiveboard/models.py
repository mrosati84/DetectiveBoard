"""SQLAlchemy declarative models mirroring the live DetectiveBoard schema.

These models are the single canonical definition of the five application
tables. ``todos`` is deliberately not mapped (it is an untracked table with no
application code using it). No ORM ``relationship()`` is defined: cascades are
DB-level (``ON DELETE CASCADE``) and must stay there so delete semantics are
unchanged.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for all mapped tables."""


class User(Base):
    __tablename__: str = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class Board(Base):
    __tablename__: str = "boards"
    __table_args__: tuple[Index, ...] = (Index("ix_boards_user_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False),
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    share_token: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)


class Card(Base):
    __tablename__: str = "cards"
    __table_args__: tuple[Index, ...] = (Index("ix_cards_board_id", "board_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    board_id: Mapped[int | None] = mapped_column(
        ForeignKey("boards.id", ondelete="CASCADE"), nullable=True
    )
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    pos_x: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("100")
    )
    pos_y: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("100")
    )
    pin_position: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'center'")
    )
    inactive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    color: Mapped[str | None] = mapped_column(Text, nullable=True)
    z_index: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    width: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)


class Connection(Base):
    __tablename__: str = "connections"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("card_id_1", "card_id_2"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    card_id_1: Mapped[int | None] = mapped_column(
        ForeignKey("cards.id", ondelete="CASCADE"), nullable=True
    )
    card_id_2: Mapped[int | None] = mapped_column(
        ForeignKey("cards.id", ondelete="CASCADE"), nullable=True
    )


class Note(Base):
    __tablename__: str = "notes"
    __table_args__: tuple[Index, ...] = (Index("ix_notes_board_id", "board_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    board_id: Mapped[int | None] = mapped_column(
        ForeignKey("boards.id", ondelete="CASCADE"), nullable=True
    )
    content: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    pos_x: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("100")
    )
    pos_y: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("100")
    )
    z_index: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    width: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)


class Symbol(Base):
    __tablename__: str = "symbols"
    __table_args__: tuple[Index, ...] = (Index("ix_symbols_board_id", "board_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    board_id: Mapped[int] = mapped_column(
        ForeignKey("boards.id", ondelete="CASCADE"), nullable=False
    )
    symbol_type: Mapped[str] = mapped_column(Text, nullable=False)
    color: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'#d9412e'")
    )
    pos_x: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("100")
    )
    pos_y: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("100")
    )
    width: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)
    rotation: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    z_index: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )


class BoardCollaborator(Base):
    __tablename__: str = "board_collaborators"
    __table_args__: tuple[object, ...] = (
        UniqueConstraint(
            "board_id", "user_id", name="uq_board_collaborators_board_user"
        ),
        Index("ix_board_collaborators_board_id", "board_id"),
        Index("ix_board_collaborators_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    board_id: Mapped[int] = mapped_column(
        ForeignKey("boards.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class Notification(Base):
    __tablename__: str = "notifications"
    __table_args__: tuple[object, ...] = (
        Index(
            "ix_notifications_user_read_created",
            "user_id",
            "is_read",
            desc("created_at"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    board_id: Mapped[int | None] = mapped_column(
        ForeignKey("boards.id", ondelete="SET NULL"), nullable=True
    )
    board_name: Mapped[str] = mapped_column(Text, nullable=False)
    actor_username: Mapped[str] = mapped_column(Text, nullable=False)
    update_slug: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class BroadcastedUpdate(Base):
    __tablename__: str = "broadcasted_updates"

    slug: Mapped[str] = mapped_column(Text, primary_key=True)
    broadcasted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class RevokedToken(Base):
    __tablename__: str = "revoked_tokens"
    __table_args__: tuple[Index, ...] = (
        Index("ix_revoked_tokens_expires_at", "expires_at"),
    )

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
