"""Idempotent deploy-time sync for broadcasting published Markdown updates.

Run after ``alembic upgrade head`` (e.g. ``python -m detectiveboard.sync_updates``):
for each published update (``draft: false`` and ``notify: true``) whose slug is
not yet in ``broadcasted_updates``, records the slug and inserts one
``type='update'`` notification per currently registered user in a single
transaction.
"""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from detectiveboard.database import db_session
from detectiveboard.models import BroadcastedUpdate, User
from detectiveboard.services import notifications as notifications_service
from detectiveboard.updates import load_updates


def sync_published_updates(
    session: Session,
    updates_dir: Path | str | None = None,
) -> list[str]:
    """Broadcast any unbroadcasted published updates within ``session``.

    Returns the list of newly broadcasted slugs in chronological order.
    """
    posts = load_updates(updates_dir, include_drafts=False)
    notifiable = [post for post in posts if post.notify]
    if not notifiable:
        return []

    # Process oldest -> newest so newer updates receive higher IDs and appear first.
    notifiable.sort(key=lambda post: (post.date, post.slug))

    user_ids = [
        int(row[0])
        for row in session.execute(select(User.id).order_by(User.id)).all()
    ]

    broadcasted_slugs: list[str] = []
    for post in notifiable:
        inserted_slug = session.execute(
            pg_insert(BroadcastedUpdate)
            .values(slug=post.slug)
            .on_conflict_do_nothing(index_elements=[BroadcastedUpdate.slug])
            .returning(BroadcastedUpdate.slug)
        ).scalar_one_or_none()
        if inserted_slug is None:
            continue

        broadcasted_slugs.append(post.slug)
        if user_ids:
            notifications_service.create_notifications_for_users(
                session,
                user_ids=user_ids,
                type=notifications_service.NOTIFICATION_TYPE_UPDATE,
                board_id=None,
                board_name=post.title,
                actor_username="",
                update_slug=post.slug,
            )

    return broadcasted_slugs


def run_sync(updates_dir: Path | str | None = None) -> list[str]:
    """Run ``sync_published_updates`` inside a single DB transaction."""
    with db_session() as session:
        broadcasted = sync_published_updates(session, updates_dir=updates_dir)
        session.commit()
        return broadcasted


def main() -> None:
    _ = load_dotenv()
    broadcasted = run_sync()
    if broadcasted:
        print(f"Broadcasted {len(broadcasted)} update(s): {', '.join(broadcasted)}")
    else:
        print("No new updates to broadcast.")


if __name__ == "__main__":
    main()
