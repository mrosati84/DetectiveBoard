"""Database session helpers and shared ownership/access queries."""

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from detectiveboard.models import Board, BoardCollaborator, Card, Note


def board_belongs_to_user(session: Session, board_id: int, user_id: int) -> bool:
    return (
        session.execute(
            select(Board.id).where(Board.id == board_id, Board.user_id == user_id)
        ).first()
        is not None
    )


def card_belongs_to_user(session: Session, card_id: int, user_id: int) -> bool:
    return (
        session.execute(
            select(Card.id)
            .join(Board, Board.id == Card.board_id)
            .where(Card.id == card_id, Board.user_id == user_id)
        ).first()
        is not None
    )


def note_belongs_to_user(session: Session, note_id: int, user_id: int) -> bool:
    return (
        session.execute(
            select(Note.id)
            .join(Board, Board.id == Note.board_id)
            .where(Note.id == note_id, Board.user_id == user_id)
        ).first()
        is not None
    )


def _collaborator_exists(user_id: int):
    return exists(
        select(BoardCollaborator.id).where(
            BoardCollaborator.board_id == Board.id,
            BoardCollaborator.user_id == user_id,
        )
    )


def user_can_access_board(session: Session, board_id: int, user_id: int) -> bool:
    return (
        session.execute(
            select(Board.id).where(
                Board.id == board_id,
                or_(Board.user_id == user_id, _collaborator_exists(user_id)),
            )
        ).first()
        is not None
    )


def card_accessible_by_user(session: Session, card_id: int, user_id: int) -> bool:
    return (
        session.execute(
            select(Card.id)
            .join(Board, Board.id == Card.board_id)
            .where(
                Card.id == card_id,
                or_(Board.user_id == user_id, _collaborator_exists(user_id)),
            )
        ).first()
        is not None
    )


def note_accessible_by_user(session: Session, note_id: int, user_id: int) -> bool:
    return (
        session.execute(
            select(Note.id)
            .join(Board, Board.id == Note.board_id)
            .where(
                Note.id == note_id,
                or_(Board.user_id == user_id, _collaborator_exists(user_id)),
            )
        ).first()
        is not None
    )
