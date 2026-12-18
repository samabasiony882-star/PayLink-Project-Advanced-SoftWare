from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    String,
    DateTime,
    ForeignKey,
    Numeric,
    JSON,
    Text,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Payment(Base):
    __tablename__ = "payments"

    __table_args__ = (
        Index("ix_payments_customer_created", "customer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    payment_reference: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )

    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True
    )

    agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    biller_code: Mapped[str] = mapped_column(String(50), nullable=False)

    service_category: Mapped[str] = mapped_column(String(50), nullable=False)

    customer_data: Mapped[dict] = mapped_column(JSON, nullable=False)

    bill_reference: Mapped[str] = mapped_column(String(100), nullable=False)

    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    fee: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    state: Mapped[str] = mapped_column(
        String(30), default="Initiated", nullable=False
    )

    hold_id: Mapped[int | None] = mapped_column(
        ForeignKey("wallet_holds.id"), nullable=True
    )

    biller_transaction_id: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    payment_channel: Mapped[str] = mapped_column(String(20), default="WALLET", nullable=False)
    fee_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class PaymentStateTransition(Base):
    __tablename__ = "payment_state_transitions"

    id: Mapped[int] = mapped_column(primary_key=True)

    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id"), nullable=False, index=True
    )

    from_state: Mapped[str | None] = mapped_column(String(30), nullable=True)

    to_state: Mapped[str] = mapped_column(String(30), nullable=False)

    reason: Mapped[str] = mapped_column(Text, default="")

    transitioned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

class BillerAttempt(Base):
    __tablename__ = "biller_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), nullable=False, index=True)
    request_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    response_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
