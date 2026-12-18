"""Reconciliation domain types (mirrors the ``ReconciliationReport`` entity)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional


class DiscrepancyType(str, Enum):
    # Hard Case #7: settled by the biller, but PayLink has the payment as Failed.
    FAILED_IN_PAYLINK_SETTLED = "FailedInPayLinkButSettled"
    MISSING_IN_PAYLINK = "MissingInPayLink"
    MISSING_IN_SETTLEMENT = "MissingInSettlement"
    PENDING_NOT_SETTLED = "PendingNotSettled"
    STATUS_MISMATCH = "StatusMismatch"
    AMOUNT_MISMATCH = "AmountMismatch"
    LEDGER_MISMATCH = "LedgerMismatch"
    DUPLICATE_IN_SETTLEMENT = "DuplicateInSettlement"


class Severity(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class ReportStatus(str, Enum):
    GENERATED = "Generated"
    REVIEWED = "Reviewed"


@dataclass(frozen=True)
class SettlementRecord:
    line_number: int
    reference_number: str
    biller_code: str
    amount: Decimal
    currency: str
    status: str  # normalised upper-case: SETTLED | REJECTED | REVERSED


@dataclass(frozen=True)
class PaymentRecord:
    """Read-model of ``Payment`` needed for reconciliation (integration adapter output)."""

    payment_id: str
    reference_number: str
    biller_code: str
    bill_amount: Decimal
    total_amount: Decimal
    current_state: str  # Initiated|FundsHeld|SentToBiller|Completed|Failed|Unknown|Refunded
    payment_date: date


@dataclass(frozen=True)
class Discrepancy:
    type: DiscrepancyType
    severity: Severity
    reference_number: str
    detail: str
    paylink_state: Optional[str] = None
    paylink_amount: Optional[Decimal] = None
    settlement_status: Optional[str] = None
    settlement_amount: Optional[Decimal] = None
    payment_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type.value,
            "severity": self.severity.value,
            "reference_number": self.reference_number,
            "detail": self.detail,
            "paylink_state": self.paylink_state,
            "paylink_amount": None if self.paylink_amount is None else str(self.paylink_amount),
            "settlement_status": self.settlement_status,
            "settlement_amount": (
                None if self.settlement_amount is None else str(self.settlement_amount)
            ),
            "payment_id": self.payment_id,
        }


@dataclass
class ReconciliationReport:
    biller_id: str
    settlement_date: date
    total_records_checked: int
    discrepancies: List[Discrepancy]
    report_summary: Dict[str, Any]
    report_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: ReportStatus = ReportStatus.GENERATED

    @property
    def discrepancies_count(self) -> int:
        return len(self.discrepancies)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "report_id": self.report_id,
            "biller_id": self.biller_id,
            "settlement_date": self.settlement_date.isoformat(),
            "total_records_checked": self.total_records_checked,
            "discrepancies_count": self.discrepancies_count,
            "report_summary": self.report_summary,
            "status": self.status.value,
            "discrepancies": [d.to_dict() for d in self.discrepancies],
        }
