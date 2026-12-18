"""Notification dispatcher (command invoker) with retry logic.

Retry policy: one initial attempt followed by up to ``max_retries`` (default 3)
retries with exponential backoff. If the last retry also fails, the notification
is stored as ``Undelivered``.

ASSUMPTION: "retries up to 3 times" (Hard Case #5) = 3 retries *after* the first
attempt, i.e. at most 4 provider calls and ``retry_count == 3``.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Callable

from src.notifications.commands import NotificationCommand
from src.notifications.models import NotificationStatus
from src.notifications.repository import NotificationRepository

logger = logging.getLogger(__name__)

MAX_RETRIES = 3


class NotificationDispatcher:
    def __init__(
        self,
        repository: NotificationRepository,
        max_retries: int = MAX_RETRIES,
        backoff_base_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._repo = repository
        self._max_retries = max_retries
        self._backoff = backoff_base_seconds
        self._sleep = sleep
        self._clock = clock

    def dispatch(self, command: NotificationCommand) -> NotificationStatus:
        """Execute the command, retrying on failure. Never raises."""
        notification = command.notification
        self._repo.save(notification)

        while True:
            notification.last_attempt_at = self._clock()
            try:
                command.execute()
            except Exception as exc:  # noqa: BLE001 - any provider failure is retryable
                notification.last_error = str(exc)
                if notification.retry_count >= self._max_retries:
                    notification.status = NotificationStatus.UNDELIVERED
                    self._repo.save(notification)
                    logger.warning(
                        "Notification %s (%s) undelivered after %d retries: %s",
                        notification.notification_id,
                        notification.channel.value,
                        notification.retry_count,
                        exc,
                    )
                    return notification.status
                notification.status = NotificationStatus.FAILED
                notification.retry_count += 1
                self._repo.save(notification)
                self._sleep(self._backoff * (2 ** (notification.retry_count - 1)))
            else:
                notification.status = NotificationStatus.DELIVERED
                notification.last_error = None
                self._repo.save(notification)
                return notification.status
