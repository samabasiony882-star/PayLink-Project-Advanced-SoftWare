"""Notification persistence.

``NotificationRepository`` is the integration point. ``InMemoryNotificationRepository``
is for tests; ``SqlAlchemyNotificationRepository`` persists to PostgreSQL.

ASSUMPTION: ``src/database.py`` (teammate) is not visible, so the SQLAlchemy repo
declares its own declarative ``Base`` and table ``notifications``. If the team has
a shared ``Base``, swap it in ``NotificationRow`` and drop ``create_all``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Dict, List, Optional, Protocol

from sqlalchemy import JSON, DateTime, Integer, String, Text, Uuid, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from src.notifications.models import Channel, Notification, NotificationStatus


class NotificationRepository(Protocol):
    def save(self, notification: Notification) -> None: ...

    def get(self, notification_id: str) -> Optional[Notification]: ...

    def list_for_payment(self, payment_id: str) -> List[Notification]: ...


class InMemoryNotificationRepository:
    def __init__(self) -> None:
        self._items: Dict[str, Notification] = {}

    def save(self, notification: Notification) -> None:
        self._items[notification.notification_id] = notification

    def get(self, notification_id: str) -> Optional[Notification]:
        return self._items.get(notification_id)

    def list_for_payment(self, payment_id: str) -> List[Notification]:
        return [n for n in self._items.values() if n.payment_id == payment_id]


class _Base(DeclarativeBase):
    pass


class NotificationRow(_Base):
    __tablename__ = "notifications"

    notification_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    payment_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    channel: Mapped[str] = mapped_column(String(16))
    template_code: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), index=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class SqlAlchemyNotificationRepository:
    def __init__(self, session_factory: "sessionmaker[Session]") -> None:
        self._session_factory = session_factory

    @classmethod
    def from_url(cls, database_url: str) -> "SqlAlchemyNotificationRepository":
        engine = create_engine(database_url, future=True)
        _Base.metadata.create_all(engine)
        return cls(sessionmaker(engine, expire_on_commit=False))

    def save(self, notification: Notification) -> None:
        with self._session_factory() as session:
            row = session.get(NotificationRow, uuid.UUID(notification.notification_id))
            if row is None:
                row = NotificationRow(notification_id=uuid.UUID(notification.notification_id))
                session.add(row)
            row.user_id = notification.user_id
            row.payment_id = notification.payment_id
            row.channel = notification.channel.value
            row.template_code = notification.template_code
            row.payload = notification.payload
            row.status = notification.status.value
            row.retry_count = notification.retry_count
            row.last_attempt_at = notification.last_attempt_at
            row.last_error = notification.last_error
            session.commit()

    def get(self, notification_id: str) -> Optional[Notification]:
        with self._session_factory() as session:
            row = session.get(NotificationRow, uuid.UUID(notification_id))
            return self._to_domain(row) if row else None

    def list_for_payment(self, payment_id: str) -> List[Notification]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(NotificationRow).where(NotificationRow.payment_id == payment_id)
            ).all()
            return [self._to_domain(r) for r in rows]

    @staticmethod
    def _to_domain(row: NotificationRow) -> Notification:
        return Notification(
            notification_id=str(row.notification_id),
            user_id=row.user_id,
            payment_id=row.payment_id,
            channel=Channel(row.channel),
            template_code=row.template_code,
            payload=row.payload,
            status=NotificationStatus(row.status),
            retry_count=row.retry_count,
            last_attempt_at=row.last_attempt_at,
            last_error=row.last_error,
        )
