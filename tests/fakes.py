"""Test doubles for teammate-owned integration points and for Redis."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from src.notifications.models import Contact
from src.reconciliation.models import PaymentRecord


class FakeRedis:
    """Minimal Redis Streams double (xadd / xgroup_create / xreadgroup / xack)."""

    def __init__(self, fail_xadd: bool = False) -> None:
        self.streams: Dict[str, List[tuple]] = defaultdict(list)
        self.groups: Dict[tuple, int] = {}
        self.acked: List[str] = []
        self.fail_xadd = fail_xadd
        self._counter = 0

    def xadd(self, name, fields, maxlen=None, approximate=True):
        if self.fail_xadd:
            raise ConnectionError("redis down")
        self._counter += 1
        message_id = f"{self._counter}-0"
        self.streams[name].append((message_id, dict(fields)))
        return message_id

    def xgroup_create(self, name, groupname, id="0", mkstream=False):
        if (name, groupname) in self.groups:
            raise RuntimeError("BUSYGROUP Consumer Group name already exists")
        self.streams.setdefault(name, [])
        self.groups[(name, groupname)] = 0

    def xreadgroup(self, groupname, consumername, streams, count=None, block=None):
        (name, _), = streams.items()
        position = self.groups[(name, groupname)]
        batch = self.streams[name][position : position + (count or 10)]
        self.groups[(name, groupname)] = position + len(batch)
        return [[name, batch]] if batch else []

    def xack(self, name, groupname, message_id):
        self.acked.append(message_id)

    def xlen(self, name):
        return len(self.streams.get(name, []))

    def xrange(self, name, min="-", max="+", count=None):
        def key(message_id):
            return int(message_id.split("-")[0])

        low = float("-inf") if min == "-" else key(min)
        high = float("inf") if max == "+" else key(max)
        found = [(i, dict(f)) for i, f in self.streams.get(name, []) if low <= key(i) <= high]
        return found[:count] if count else found

    def xdel(self, name, *ids):
        before = len(self.streams.get(name, []))
        self.streams[name] = [(i, f) for i, f in self.streams.get(name, []) if i not in ids]
        return before - len(self.streams[name])


class FakeDirectory:
    def __init__(self, contacts: Dict[str, Contact]) -> None:
        self._contacts = contacts

    def get_contact(self, user_id: str) -> Optional[Contact]:
        return self._contacts.get(user_id)


class RecordingGateway:
    """Gateway double: records calls and can be told to fail."""

    def __init__(self, fail: bool = False, fail_times: Optional[int] = None) -> None:
        self.fail = fail
        self.fail_times = fail_times
        self.calls: List[tuple] = []

    def deliver(self, to: str, subject: str, body: str) -> None:
        self.calls.append((to, subject, body))
        if self.fail_times is not None:
            if len(self.calls) <= self.fail_times:
                raise ConnectionError("provider timeout")
            return
        if self.fail:
            raise ConnectionError("SMS provider unavailable")


class FakePaymentReader:
    def __init__(self, payments: Sequence[PaymentRecord]) -> None:
        self._payments = list(payments)

    def find_by_reference(self, reference_number: str) -> Optional[PaymentRecord]:
        return next((p for p in self._payments if p.reference_number == reference_number), None)

    def list_for_biller_on(self, biller_code: str, day: date) -> Sequence[PaymentRecord]:
        return [p for p in self._payments if p.biller_code == biller_code and p.payment_date == day]


class FakeLedger:
    def __init__(self, totals: Dict[str, Decimal]) -> None:
        self._totals = totals

    def net_debit_for_payment(self, payment_id: str) -> Decimal:
        return self._totals.get(payment_id, Decimal("0"))
