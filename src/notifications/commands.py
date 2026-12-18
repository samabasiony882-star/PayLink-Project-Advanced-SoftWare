"""Command pattern: each notification is wrapped in a command that knows how to
send itself through its channel. The dispatcher (invoker) only calls ``execute``."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict

from src.notifications import templates
from src.notifications.models import Channel, Notification
from src.notifications.senders import EmailSender, PushSender, SMSSender, _BaseSender


class NotificationCommand(ABC):
    def __init__(self, notification: Notification, sender: _BaseSender, recipient: str) -> None:
        self.notification = notification
        self._sender = sender
        self._recipient = recipient

    @abstractmethod
    def execute(self) -> None:
        """Send the message. Raises ``ProviderError`` on failure."""


class SendSMSCommand(NotificationCommand):
    def execute(self) -> None:
        _, body = templates.render(self.notification.template_code, self.notification.payload)
        self._sender.send(self._recipient, "", body)


class SendEmailCommand(NotificationCommand):
    def execute(self) -> None:
        subject, body = templates.render(self.notification.template_code, self.notification.payload)
        self._sender.send(self._recipient, subject, body)


class SendPushCommand(NotificationCommand):
    def execute(self) -> None:
        title, body = templates.render(self.notification.template_code, self.notification.payload)
        self._sender.send(self._recipient, title, body)


class CommandFactory:
    def __init__(self, sms: SMSSender, email: EmailSender, push: PushSender) -> None:
        self._senders: Dict[Channel, tuple] = {
            Channel.SMS: (SendSMSCommand, sms),
            Channel.EMAIL: (SendEmailCommand, email),
            Channel.PUSH: (SendPushCommand, push),
        }

    def create(self, notification: Notification, recipient: str) -> NotificationCommand:
        command_cls, sender = self._senders[notification.channel]
        return command_cls(notification, sender, recipient)
