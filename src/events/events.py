"""Domain events published on the PayLink event bus.

ASSUMPTION (event payload): ``payment.*`` events carry at least
``payment_id``, ``reference_number``, ``customer_id``, ``total_amount`` and
``currency``. Teammates publishing events must follow this shape; see
``payment_event`` for a helper that builds it from a payment object.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict

PAYMENT_COMPLETED = "payment.completed"
PAYMENT_FAILED = "payment.failed"
PAYMENT_UNKNOWN = "payment.unknown"
RECONCILIATION_REQUESTED = "reconciliation.requested"

WILDCARD = "*"


@dataclass(frozen=True)
class Event:
    event_type: str
    payload: Dict[str, Any]
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    occurred_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_json(self) -> str:
        return json.dumps(
            {
                "event_id": self.event_id,
                "event_type": self.event_type,
                "occurred_at": self.occurred_at,
                "payload": self.payload,
            },
            default=str,
        )

    @classmethod
    def from_json(cls, raw: str) -> "Event":
        data = json.loads(raw)
        return cls(
            event_type=data["event_type"],
            payload=data.get("payload", {}),
            event_id=data["event_id"],
            occurred_at=data["occurred_at"],
        )


def payment_event(event_type: str, payment: Any) -> Event:
    """Build a payment event from any object exposing the Payment columns.

    Integration point: the payment orchestrator calls
    ``bus.publish(payment_event(PAYMENT_COMPLETED, payment))`` *after* the
    payment transaction has committed. ``publish`` never raises.
    """
    return Event(
        event_type=event_type,
        payload={
            "payment_id": str(payment.payment_id),
            "reference_number": payment.reference_number,
            "customer_id": str(payment.customer_id),
            "total_amount": str(payment.total_amount),
            "currency": getattr(payment, "currency", "EGP"),
        },
    )
