from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.events.events import PAYMENT_COMPLETED
from src.events.payment_adapter import (
    PaymentAdapterError,
    adapt_payment,
    normalize_state,
    payment_event_from_member2,
    to_payment_record,
)


class State(Enum):
    SENT_TO_BILLER = "sent_to_biller"


def member2(**overrides):
    base = dict(
        payment_id=uuid4(),
        payment_reference="PL-77",
        state="COMPLETED",
        customer_id=uuid4(),
        total_amount="105.50",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_adapt_maps_member2_fields():
    p = member2()
    adapted = adapt_payment(p)
    assert adapted.reference_number == "PL-77"
    assert adapted.current_state == "Completed"
    assert adapted.customer_id == str(p.customer_id)
    assert adapted.payment_id == str(p.payment_id)
    assert adapted.total_amount == Decimal("105.50")
    assert adapted.currency == "EGP"
    assert adapt_payment(member2(currency="USD")).currency == "USD"


def test_event_from_member2_is_compatible_with_payment_event_payload():
    p = member2()
    event = payment_event_from_member2(PAYMENT_COMPLETED, p)
    assert event.payload == {
        "payment_id": str(p.payment_id),
        "reference_number": "PL-77",
        "customer_id": str(p.customer_id),
        "total_amount": "105.50",
        "currency": "EGP",
    }


def test_normalize_state_variants():
    assert normalize_state("Completed") == "Completed"
    assert normalize_state(State.SENT_TO_BILLER) == "SentToBiller"
    assert normalize_state("funds_held") == "FundsHeld"
    assert normalize_state("WeirdNewState") == "WeirdNewState"  # unknown passes through


def test_to_payment_record_with_explicit_and_fallback_fields():
    p = member2(biller_code="ELEC", bill_amount=100, created_at=datetime(2026, 12, 16, 23, 5))
    record = to_payment_record(p)
    assert (record.biller_code, record.bill_amount) == ("ELEC", Decimal("100"))
    assert record.payment_date == date(2026, 12, 16)
    assert record.current_state == "Completed"

    explicit = to_payment_record(
        member2(), biller_code="WATER", bill_amount=Decimal("1"), payment_date=date(2026, 1, 2)
    )
    assert explicit.biller_code == "WATER" and explicit.payment_date == date(2026, 1, 2)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({}, "biller_code"),
        ({"biller_code": "E"}, "bill_amount"),
        ({"biller_code": "E", "bill_amount": 1}, "payment_date"),
        ({"biller_code": "E", "bill_amount": "x", "payment_date": date.today()}, "valid amount"),
    ],
)
def test_to_payment_record_errors(kwargs, message):
    with pytest.raises(PaymentAdapterError, match=message):
        to_payment_record(member2(), **kwargs)


def test_missing_required_field_and_bad_amount():
    @dataclass
    class Incomplete:
        payment_id: str = "p"

    with pytest.raises(PaymentAdapterError, match="payment_reference"):
        adapt_payment(Incomplete())
    with pytest.raises(PaymentAdapterError, match="valid amount"):
        adapt_payment(member2(total_amount="abc"))
