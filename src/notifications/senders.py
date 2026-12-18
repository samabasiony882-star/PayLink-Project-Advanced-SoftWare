"""Channel senders.

Each sender wraps an external provider *gateway*. Gateways are tiny protocols so
a real provider (Twilio/Vonage, SES/SMTP, FCM) can be plugged in without touching
the retry logic. ``ConsoleGateway`` is the dev default and only logs.

ASSUMPTION: no real SMS/email/push provider is chosen yet, so the concrete
provider adapters are integration points owned by whoever picks the provider.
"""

from __future__ import annotations

import logging
from typing import Protocol

from src.notifications.models import ProviderError

logger = logging.getLogger(__name__)


class Gateway(Protocol):
    def deliver(self, to: str, subject: str, body: str) -> None:
        """Send one message. Must raise on failure (any exception)."""


class ConsoleGateway:
    """Development gateway: logs instead of calling a provider."""

    def __init__(self, name: str) -> None:
        self.name = name

    def deliver(self, to: str, subject: str, body: str) -> None:
        logger.info("[%s] to=%s subject=%r body=%r", self.name, to, subject, body)


class _BaseSender:
    channel_name = "base"

    def __init__(self, gateway: Gateway) -> None:
        self._gateway = gateway

    def send(self, to: str, subject: str, body: str) -> None:
        try:
            self._gateway.deliver(to, subject, body)
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - normalise provider errors
            raise ProviderError(f"{self.channel_name} provider error: {exc}") from exc


class SMSSender(_BaseSender):
    channel_name = "SMS"


class EmailSender(_BaseSender):
    channel_name = "Email"


class PushSender(_BaseSender):
    channel_name = "Push"
