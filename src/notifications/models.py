"""Notification domain model (mirrors the ``Notification`` entity in the ER diagram)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional


class Channel(str, Enum):
    SMS = "SMS"
    EMAIL = "Email"
    PUSH = "Push"


class NotificationStatus(str, Enum):
    PENDING = "Pending"
    DELIVERED = "Delivered"
    FAILED = "Failed"  # last attempt failed, retries remain
    UNDELIVERED = "Undelivered"  # retries exhausted


@dataclass
class Notification:
    user_id: str
    channel: Channel
    template_code: str
    payload: Dict[str, Any]
    payment_id: Optional[str] = None
    notification_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: NotificationStatus = NotificationStatus.PENDING
    retry_count: int = 0
    last_attempt_at: Optional[datetime] = None
    last_error: Optional[str] = None


@dataclass(frozen=True)
class Contact:
    """Where a user can be reached. Any field may be missing."""

    email: Optional[str] = None
    phone_number: Optional[str] = None
    push_token: Optional[str] = None

    def address_for(self, channel: Channel) -> Optional[str]:
        return {
            Channel.SMS: self.phone_number,
            Channel.EMAIL: self.email,
            Channel.PUSH: self.push_token,
        }[channel]


class ProviderError(Exception):
    """Raised by a sender when the external provider is down or rejects the message."""
