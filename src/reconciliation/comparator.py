"""Compare a parsed settlement file with PayLink's payment and ledger records."""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional, Protocol, Sequence

from src.reconciliation.models import (
    Discrepancy,
    DiscrepancyType,
    PaymentRecord,
    ReconciliationReport,
    SettlementRecord,
    Severity,
)

# Which PayLink state is consistent with each settlement status.
# NOTE: the payments state machine (Member 2) does not currently define "Refunded",
# so a REVERSED settlement line can never match today and is always flagged for
# manual review. The entry is kept so it starts matching if the state is added.
_EXPECTED_STATE = {
    "SETTLED": {"Completed"},
    "REJECTED": {"Failed"},
    "REVERSED": {"Refunded"},
}
_UNRESOLVED_STATES = {"SentToBiller", "Unknown"}


class PaymentReader(Protocol):
    """Integration point: adapter over the teammate's Payment table."""

    def find_by_reference(self, reference_number: str) -> Optional[PaymentRecord]: ...

    def list_for_biller_on(self, biller_code: str, day: date) -> Sequence[PaymentRecord]: ...


class LedgerReader(Protocol):
    """Integration point: adapter over the teammate's LedgerEntry table."""

    def net_debit_for_payment(self, payment_id: str) -> Decimal: ...


class SettlementComparator:
    def __init__(self, payments: PaymentReader, ledger: Optional[LedgerReader] = None) -> None:
        self._payments = payments
        self._ledger = ledger

    def compare(
        self,
        biller_id: str,
        biller_code: str,
        settlement_date: date,
        records: Sequence[SettlementRecord],
        parse_errors: Sequence[str] = (),
    ) -> ReconciliationReport:
        discrepancies: List[Discrepancy] = []

        counts = Counter(r.reference_number for r in records)
        first_seen: Dict[str, SettlementRecord] = {}
        for record in records:
            first_seen.setdefault(record.reference_number, record)
        for ref, n in counts.items():
            if n > 1:
                discrepancies.append(
                    Discrepancy(
                        DiscrepancyType.DUPLICATE_IN_SETTLEMENT,
                        Severity.HIGH,
                        ref,
                        f"Reference appears {n} times in the settlement file",
                        settlement_status=first_seen[ref].status,
                        settlement_amount=first_seen[ref].amount,
                    )
                )

        seen_references = set()
        for record in first_seen.values():
            seen_references.add(record.reference_number)
            payment = self._payments.find_by_reference(record.reference_number)
            discrepancies.extend(self._check_record(record, payment))

        # PayLink payments for that day/biller that the file does not mention.
        for payment in self._payments.list_for_biller_on(biller_code, settlement_date):
            if payment.reference_number in seen_references:
                continue
            if payment.current_state == "Completed":
                discrepancies.append(
                    Discrepancy(
                        DiscrepancyType.MISSING_IN_SETTLEMENT,
                        Severity.HIGH,
                        payment.reference_number,
                        "Completed in PayLink but absent from the settlement file",
                        paylink_state=payment.current_state,
                        paylink_amount=payment.bill_amount,
                        payment_id=payment.payment_id,
                    )
                )
            elif payment.current_state in _UNRESOLVED_STATES:
                discrepancies.append(
                    Discrepancy(
                        DiscrepancyType.PENDING_NOT_SETTLED,
                        Severity.MEDIUM,
                        payment.reference_number,
                        f"PayLink state is {payment.current_state}; biller did not settle it",
                        paylink_state=payment.current_state,
                        paylink_amount=payment.bill_amount,
                        payment_id=payment.payment_id,
                    )
                )

        discrepancies.sort(key=lambda d: (_SEVERITY_ORDER[d.severity], d.reference_number))
        by_type = Counter(d.type.value for d in discrepancies)
        summary = {
            "biller_code": biller_code,
            "settlement_records": len(records),
            "unique_references": len(first_seen),
            "parse_errors": list(parse_errors),
            "discrepancies_by_type": dict(by_type),
            "requires_review": [
                d.reference_number for d in discrepancies if d.severity is Severity.HIGH
            ],
        }
        return ReconciliationReport(
            biller_id=biller_id,
            settlement_date=settlement_date,
            total_records_checked=len(first_seen),
            discrepancies=discrepancies,
            report_summary=summary,
        )

    def _check_record(
        self, record: SettlementRecord, payment: Optional[PaymentRecord]
    ) -> List[Discrepancy]:
        if payment is None:
            return [
                Discrepancy(
                    DiscrepancyType.MISSING_IN_PAYLINK,
                    Severity.HIGH,
                    record.reference_number,
                    "Present in the settlement file but unknown to PayLink",
                    settlement_status=record.status,
                    settlement_amount=record.amount,
                )
            ]

        common = dict(
            reference_number=record.reference_number,
            paylink_state=payment.current_state,
            paylink_amount=payment.bill_amount,
            settlement_status=record.status,
            settlement_amount=record.amount,
            payment_id=payment.payment_id,
        )
        found: List[Discrepancy] = []

        if record.status == "SETTLED" and payment.current_state == "Failed":
            # Hard Case #7: money moved at the biller although PayLink recorded a failure.
            found.append(
                Discrepancy(
                    type=DiscrepancyType.FAILED_IN_PAYLINK_SETTLED,
                    severity=Severity.HIGH,
                    detail=(
                        "Settled in the settlement file but marked Failed in PayLink "
                        "- review required"
                    ),
                    **common,
                )
            )
        elif payment.current_state not in _EXPECTED_STATE.get(record.status, frozenset()):
            found.append(
                Discrepancy(
                    type=DiscrepancyType.STATUS_MISMATCH,
                    severity=Severity.HIGH,
                    detail=self._status_mismatch_detail(record, payment),
                    **common,
                )
            )

        if record.amount != payment.bill_amount:
            found.append(
                Discrepancy(
                    type=DiscrepancyType.AMOUNT_MISMATCH,
                    severity=Severity.HIGH,
                    detail=(
                        f"Settlement amount {record.amount} != "
                        f"PayLink bill amount {payment.bill_amount}"
                    ),
                    **common,
                )
            )

        if self._ledger is not None and payment.current_state == "Completed":
            net = self._ledger.net_debit_for_payment(payment.payment_id)
            if net != payment.total_amount:
                found.append(
                    Discrepancy(
                        type=DiscrepancyType.LEDGER_MISMATCH,
                        severity=Severity.MEDIUM,
                        detail=f"Ledger net debit {net} != payment total {payment.total_amount}",
                        **common,
                    )
                )
        return found


    @staticmethod
    def _status_mismatch_detail(record: SettlementRecord, payment: PaymentRecord) -> str:
        if record.status not in _EXPECTED_STATE:
            return (
                f"Unrecognised settlement status '{record.status}' "
                f"(PayLink state {payment.current_state}) - review required"
            )
        detail = (
            f"Settlement status {record.status} does not match "
            f"PayLink state {payment.current_state}"
        )
        if record.status == "REVERSED":
            detail += " (PayLink has no Refunded state; reversal needs manual handling)"
        return detail


_SEVERITY_ORDER = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2}
