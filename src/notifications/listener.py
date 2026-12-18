"""Event listener that turns ``payment.completed`` into notifications."""

from __future__ import annotations

import logging
from typing import Iterable, Optional, Protocol

from src.events.events import PAYMENT_COMPLETED, Event
from src.notifications import templates
from src.notifications.commands import CommandFactory
from src.notifications.models import Channel, Contact, Notification, NotificationStatus
from src.notifications.repository import NotificationRepository
from src.notifications.service import NotificationDispatcher

logger = logging.getLogger(__name__)

DEFAULT_CHANNELS = (Channel.SMS, Channel.EMAIL, Channel.PUSH)

_PAYMENT_COMPLETED_TEMPLATES = {
    Channel.SMS: templates.PAYMENT_COMPLETED_SMS,
    Channel.EMAIL: templates.PAYMENT_COMPLETED_EMAIL,
    Channel.PUSH: templates.PAYMENT_COMPLETED_PUSH,
}


class UserDirectory(Protocol):
    """Integration point: look up how to reach a user (teammate's User module)."""

    def get_contact(self, user_id: str) -> Optional[Contact]: ...


class PaymentNotificationListener:
    def __init__(
        self,
        directory: UserDirectory,
        factory: CommandFactory,
        dispatcher: NotificationDispatcher,
        repository: NotificationRepository,
        channels: Iterable[Channel] = DEFAULT_CHANNELS,
    ) -> None:
        self._directory = directory
        self._factory = factory
        self._dispatcher = dispatcher
        self._repo = repository
        self._channels = tuple(channels)

    def register(self, bus) -> None:
        bus.subscribe(PAYMENT_COMPLETED, self.on_payment_completed)

    def on_payment_completed(self, event: Event) -> None:
        payload = event.payload
        user_id = payload["customer_id"]
        contact = self._directory.get_contact(user_id)

        # Channels are independent: one failing channel never blocks the others.
        for channel in self._channels:
            notification = Notification(
                user_id=user_id,
                channel=channel,
                template_code=_PAYMENT_COMPLETED_TEMPLATES[channel],
                payload=payload,
                payment_id=payload.get("payment_id"),
            )
            recipient = contact.address_for(channel) if contact else None
            if not recipient or not recipient.strip():
                notification.status = NotificationStatus.UNDELIVERED
                notification.last_error = (
                    f"no recipient address for channel {channel.value}"
                    if not recipient
                    else f"blank recipient address for channel {channel.value}"
                )
                self._repo.save(notification)
                continue
            self._dispatcher.dispatch(self._factory.create(notification, recipient.strip()))
