"""TEMPORARY adapter for Member 2's payment shape.

Remove once Member 2's payment model exposes the canonical field names. It lives
in Member 4's layer so no teammate code is touched.

ASSUMPTION (Member 2 shape): the payment object exposes ``payment_reference``,
``state`` (str or Enum), ``customer_id`` (UUID or str), ``total_amount`` and
``payment_id``. For ``to_payment_record`` it additionally needs a bill amount
(``bill_amount``, or pass ``bill_amount=``), a biller code (``biller_code``, or
pass ``biller_code=``) and a date (``created_at``/``payment_date``, or pass
``payment_date=``). Anything missing raises ``PaymentAdapterError`` instead of
guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from src.events.events import Event, payment_event
from src.reconciliation.models import PaymentRecord

DEFAULT_CURRENCY = "EGP"

_CANONICAL_STATES = {
    "initiated": "Initiated",
    "fundsheld": "FundsHeld",
    "senttobiller": "SentToBiller",
    "completed": "Completed",
    "failed": "Failed",
    "unknown": "Unknown",
    "refunded": "Refunded",
}


class PaymentAdapterError(ValueError):
    """The Member 2 payment object lacks a field PayLink's layer needs."""


@dataclass(frozen=True)
class AdaptedPayment:
    """Duck-types the attributes ``payment_event`` reads."""

    payment_id: str
    reference_number: str
    customer_id: str
    total_amount: Decimal
    current_state: str
    currency: str = DEFAULT_CURRENCY


def normalize_state(state: Any) -> str:
    """Accept ``"Completed"``, ``"COMPLETED"``, ``"sent_to_biller"`` or an Enum."""
    raw = str(getattr(state, "value", state))
    return _CANONICAL_STATES.get(re.sub(r"[^a-z]", "", raw.lower()), raw)


def _require(payment: Any, name: str) -> Any:
    value = getattr(payment, name, None)
    if value is None:
        raise PaymentAdapterError(f"Member 2 payment is missing '{name}'")
    return value


def _decimal(value: Any, name: str) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise PaymentAdapterError(f"'{name}' is not a valid amount: {value!r}") from exc


def adapt_payment(payment: Any, currency: str = DEFAULT_CURRENCY) -> AdaptedPayment:
    return AdaptedPayment(
        payment_id=str(_require(payment, "payment_id")),
        reference_number=str(_require(payment, "payment_reference")),
        customer_id=str(_require(payment, "customer_id")),
        total_amount=_decimal(_require(payment, "total_amount"), "total_amount"),
        current_state=normalize_state(_require(payment, "state")),
        currency=getattr(payment, "currency", None) or currency,
    )


def payment_event_from_member2(event_type: str, payment: Any) -> Event:
    """``bus.publish(payment_event_from_member2(PAYMENT_COMPLETED, payment))``."""
    return payment_event(event_type, adapt_payment(payment))


def to_payment_record(
    payment: Any,
    biller_code: Optional[str] = None,
    bill_amount: Optional[Decimal] = None,
    payment_date: Optional[date] = None,
) -> PaymentRecord:
    adapted = adapt_payment(payment)
    biller = biller_code or getattr(payment, "biller_code", None)
    if not biller:
        raise PaymentAdapterError("biller_code is required (not on the payment)")
    bill = bill_amount if bill_amount is not None else getattr(payment, "bill_amount", None)
    if bill is None:
        raise PaymentAdapterError("bill_amount is required (not on the payment)")
    when = (
        payment_date
        or getattr(payment, "payment_date", None)
        or getattr(payment, "created_at", None)
    )
    if when is None:
        raise PaymentAdapterError("payment_date is required (no payment_date/created_at)")
    if isinstance(when, datetime):
        when = when.date()
    return PaymentRecord(
        payment_id=adapted.payment_id,
        reference_number=adapted.reference_number,
        biller_code=biller,
        bill_amount=_decimal(bill, "bill_amount"),
        total_amount=adapted.total_amount,
        current_state=adapted.current_state,
        payment_date=when,
    )
