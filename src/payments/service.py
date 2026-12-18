from __future__ import annotations
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from zoneinfo import ZoneInfo

from .models import Payment, PaymentStateTransition, BillerAttempt
from .schemas import PaymentCreate, PaymentStatus, BillerPaymentRequest, UnifiedPaymentResponse
from .states import PaymentStateMachine, InvalidPaymentTransition
from .billers import get_biller
from ..fees.strategies import FeeCalculator
from ..fees.models import PromotionRecord, AgentCommission
from ..fees.commissions import CommissionCalculator
from ..wallet.models import User, Wallet, LedgerEntry, WalletHold, AuditLog
from ..wallet.services import create_hold, finish_hold, BusinessError, audit

EGYPT_TZ = ZoneInfo("Africa/Cairo")
CENT = Decimal("0.01")

class PaymentError(Exception):
    pass

class PaymentService:
    """Coordinates payment validation, wallet holds, biller calls and finalization."""
    def __init__(self, db: Session):
        self.db = db
        self.fees = FeeCalculator()

    def _transition(self, payment: Payment, target: PaymentStatus, reason: str = ""):
        machine = PaymentStateMachine(payment.state)
        old, new = machine.transition_to(target)
        payment.state = new.value
        payment.updated_at = datetime.now(timezone.utc)
        self.db.add(PaymentStateTransition(payment_id=payment.id, from_state=old.value,
                                           to_state=new.value, reason=reason))
        audit(self.db, payment.customer_id, "PAYMENT_STATE_CHANGED", "Payment",
              payment.payment_reference, f"{old.value} -> {new.value}: {reason}")

    def _active_promotion(self, biller_code: str, now: datetime):
        rows = self.db.scalars(select(PromotionRecord).where(
            PromotionRecord.active.is_(True),
            PromotionRecord.start_date <= now,
            PromotionRecord.end_date >= now,
        )).all()
        matches = [r for r in rows if r.biller_code.upper() == biller_code.upper()]
        if len(matches) > 1:
            raise PaymentError("Overlapping promotions for one biller are unsupported")
        return matches[0] if matches else None

    def _fee(self, data: PaymentCreate, now: datetime) -> Decimal:
        promotion_record = self._active_promotion(data.biller_code, now)
        promotion = None
        if promotion_record:
            from ..fees.promotions import Promotion
            promotion = Promotion(promotion_record.name, promotion_record.start_date,
                                 promotion_record.end_date, promotion_record.active)
        return self.fees.calculate_fee(data.service_category, data.amount, promotion, now).quantize(CENT)

    def _validate_limits_and_velocity(self, user: User, amount: Decimal, now: datetime):
        # User may not define blocked_until (e.g. current wallet model), so read it safely.
        blocked_until = getattr(user, "blocked_until", None)
        if blocked_until:
            if blocked_until.tzinfo is None:
                blocked_until = blocked_until.replace(tzinfo=timezone.utc)
            if now < blocked_until:
                raise PaymentError("Account is temporarily blocked by the payment velocity rule")
            if hasattr(user, "blocked_until"):
                user.blocked_until = None
            user.is_frozen = False
            wallet = self.db.scalar(select(Wallet).where(Wallet.user_id == user.id).with_for_update())
            if wallet: wallet.is_frozen = False
        if amount < Decimal("5.00") or amount > Decimal("10000.00"):
            raise PaymentError("Payment amount must be between 5 and 10,000 EGP")
        day_start = datetime.combine(now.astimezone(EGYPT_TZ).date(), datetime.min.time(), EGYPT_TZ)
        day_end = day_start + timedelta(days=1)
        daily_states = [PaymentStatus.COMPLETED.value, PaymentStatus.FUNDS_HELD.value,
                        PaymentStatus.SENT_TO_BILLER.value, PaymentStatus.UNKNOWN.value]
        spent = self.db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.customer_id == user.id, Payment.created_at >= day_start,
            Payment.created_at < day_end, Payment.state.in_(daily_states))) or Decimal("0.00")
        daily_limit = Decimal("30000.00") if user.is_verified else Decimal("5000.00")
        if Decimal(spent) + amount > daily_limit:
            raise PaymentError(f"Daily payment limit of {daily_limit} EGP exceeded")
        # Count all attempts, including rejected ones, by their Initiated rows.
        window_start = now - timedelta(seconds=60)
        attempts = self.db.scalar(select(func.count(Payment.id)).where(
            Payment.customer_id == user.id, Payment.created_at >= window_start,
            Payment.created_at <= now)) or 0
        if attempts > 5:
            user.is_frozen = True
            if hasattr(user, "blocked_until"):
                user.blocked_until = now + timedelta(minutes=10)
            wallet = self.db.scalar(select(Wallet).where(Wallet.user_id == user.id).with_for_update())
            if wallet:
                wallet.is_frozen = True
            audit(self.db, user.id, "VELOCITY_BLOCK", "User", user.id,
                  "Blocked for 10 minutes after 5 payment attempts in 60 seconds")
            raise PaymentError("Too many payment attempts. Account blocked for 10 minutes")

    def create_payment(self, data: PaymentCreate) -> Payment:
        existing = self.db.scalar(select(Payment).where(Payment.idempotency_key == data.idempotency_key))
        if existing:
            if existing.customer_id != data.customer_id:
                raise PaymentError("Idempotency key already belongs to another customer")
            return existing
        user = self.db.get(User, data.customer_id)
        if not user:
            raise PaymentError("Customer not found")
        now = datetime.now(timezone.utc)
        payment = Payment(payment_reference=f"PAY-{uuid4().hex.upper()}",
            idempotency_key=data.idempotency_key, customer_id=data.customer_id,
            agent_id=data.agent_id, payment_channel=data.payment_channel,
            biller_code=data.biller_code, service_category=data.service_category,
            customer_data=data.customer_data, bill_reference=data.bill_reference,
            amount=data.amount, fee=Decimal("0.00"), total_amount=data.amount,
            state=PaymentStatus.INITIATED.value)
        self.db.add(payment)
        try:
            self.db.flush()
        except IntegrityError:
            self.db.rollback()
            existing = self.db.scalar(select(Payment).where(
                Payment.idempotency_key == data.idempotency_key))
            if existing and existing.customer_id == data.customer_id:
                return existing
            raise PaymentError("Duplicate idempotency key")
        self.db.add(PaymentStateTransition(payment_id=payment.id, from_state=None,
                                           to_state=PaymentStatus.INITIATED.value,
                                           reason="Payment request created"))
        try:
            self._validate_limits_and_velocity(user, data.amount, now)
            fee = self._fee(data, now)
            payment.fee = fee
            payment.total_amount = data.amount + fee
            payment.fee_snapshot = {"fee": str(fee), "captured_at": now.isoformat(),
                                    "service_category": data.service_category}
            hold = create_hold(self.db, data.customer_id, payment.total_amount,
                               f"PAYMENT-HOLD-{payment.payment_reference}", "Bill payment")
            payment.hold_id = hold.id
            self._transition(payment, PaymentStatus.FUNDS_HELD, "Funds reserved in wallet")
            self.db.commit()
        except (PaymentError, BusinessError, ValueError) as exc:
            if payment.state == PaymentStatus.INITIATED.value:
                self._transition(payment, PaymentStatus.REJECTED, str(exc))
            payment.failure_reason = str(exc)
            self.db.commit()
            return payment
        # External biller call is deliberately outside a DB transaction.
        try:
            adapter = get_biller(data.biller_code)
            response = __import__('asyncio').run(adapter.pay(BillerPaymentRequest(
                customer_data=data.customer_data, bill_reference=data.bill_reference,
                amount=data.amount, payment_reference=payment.payment_reference)))
        except LookupError as exc:
            self._record_attempt(payment, None, None, "NOT_CONFIGURED", str(exc))
            self._transition(payment, PaymentStatus.UNKNOWN, str(exc))
            self.db.commit()
            return payment
        except Exception as exc:
            self._record_attempt(payment, None, None, "ERROR", str(exc))
            self._transition(payment, PaymentStatus.UNKNOWN, "Biller outcome is uncertain")
            self.db.commit()
            return payment
        self._record_attempt(payment, {"bill_reference": data.bill_reference,
                              "amount": str(data.amount)}, response.model_dump(), response.status)
        status = str(response.status or "").strip().upper()
        if status == "SUCCESS":
            self._transition(payment, PaymentStatus.SENT_TO_BILLER, response.message)
            self.db.commit()
            self._complete(payment, response.biller_transaction_id)
        elif status == "FAILED":
            self._transition(payment, PaymentStatus.FAILED, response.message)
            payment.failure_reason = response.message
            self.db.commit()
            finish_hold(self.db, payment.hold_id, capture=False)
        else:
            # Non-final response (PENDING or anything unrecognized): keep the biller's
            # transaction id so the callback/reconciliation can match it later.
            payment.biller_transaction_id = getattr(response, "biller_transaction_id", None) or payment.biller_transaction_id
            if status == "PENDING":
                self._transition(payment, PaymentStatus.SENT_TO_BILLER, "Biller accepted; awaiting final result")
            else:
                self._transition(payment, PaymentStatus.UNKNOWN,
                                 f"Unrecognized biller status '{response.status}'; awaiting reconciliation")
            self.db.commit()
        self.db.refresh(payment)
        return payment

    def _record_attempt(self, payment, request, response, outcome, error=None):
        self.db.add(BillerAttempt(payment_id=payment.id, request_payload=request,
            response_payload=response, outcome=outcome, error_message=error))

    def _complete(self, payment: Payment, transaction_id: str | None = None):
        hold = self.db.get(WalletHold, payment.hold_id) if payment.hold_id else None
        if hold and hold.status == "ACTIVE":
            finish_hold(self.db, hold.id, capture=True)
        elif not hold or hold.status not in {"CAPTURED"}:
            raise PaymentError("Payment hold is missing or cannot be captured")
        self._transition(payment, PaymentStatus.COMPLETED, "Biller confirmed payment")
        payment.biller_transaction_id = transaction_id
        if payment.agent_id and payment.payment_channel == "AGENT_TERMINAL":
            commission = CommissionCalculator().calculate(payment.fee, "Completed", True)
            if commission > 0 and not self.db.scalar(select(AgentCommission).where(AgentCommission.payment_id == payment.id)):
                wallet = self.db.scalar(select(Wallet).where(Wallet.user_id == payment.agent_id).with_for_update())
                if wallet:
                    wallet.balance += commission
                    ref = f"AGENT-COMMISSION-{payment.payment_reference}"
                    self.db.add(LedgerEntry(wallet_id=wallet.id, entry_type="CREDIT", amount=commission,
                        reference=ref, description=f"Commission for {payment.payment_reference}"))
                    self.db.add(AgentCommission(payment_id=payment.id, agent_id=payment.agent_id,
                        amount=commission, ledger_reference=ref))
                    audit(self.db, payment.agent_id, "AGENT_COMMISSION_CREDITED", "Payment",
                          payment.payment_reference, f"{commission} EGP")
        self.db.commit()

    def process_callback(self, payment_reference: str, result: str, transaction_id: str | None = None):
        payment = self.db.scalar(select(Payment).where(Payment.payment_reference == payment_reference).with_for_update())
        if not payment:
            audit(self.db, None, "UNKNOWN_BILLER_CALLBACK", "Payment", payment_reference, result)
            self.db.commit()
            return None
        if payment.state in {PaymentStatus.COMPLETED.value, PaymentStatus.FAILED.value,
                             PaymentStatus.REJECTED.value}:
            audit(self.db, None, "DUPLICATE_BILLER_CALLBACK", "Payment", payment_reference, result)
            self.db.commit()
            return payment
        if payment.biller_code.upper() != "TOPUPNET" or payment.state not in {
            PaymentStatus.SENT_TO_BILLER.value, PaymentStatus.UNKNOWN.value}:
            raise PaymentError("Callback is not valid for this payment")
        if result.lower() == "success":
            self._complete(payment, transaction_id)
        elif result.lower() == "failed":
            self._transition(payment, PaymentStatus.FAILED, "TopUpNet failure callback")
            payment.failure_reason = "TopUpNet reported failure"
            self.db.commit()
            hold = self.db.get(WalletHold, payment.hold_id)
            if hold and hold.status == "ACTIVE": finish_hold(self.db, hold.id, capture=False)
        else:
            raise PaymentError("Callback result must be success or failed")
        self.db.refresh(payment)
        return payment

    def _capture_and_finalize(self, payment, transaction_id):
        hold = self.db.get(WalletHold, payment.hold_id)
        if hold and hold.status == "ACTIVE": finish_hold(self.db, hold.id, capture=True)
        payment.biller_transaction_id = transaction_id
        self.db.commit()

    def search_history(self, reference: str):
        payment = self.db.scalar(select(Payment).where(Payment.payment_reference == reference))
        if not payment: return None
        transitions = self.db.scalars(select(PaymentStateTransition).where(
            PaymentStateTransition.payment_id == payment.id).order_by(PaymentStateTransition.transitioned_at)).all()
        hold = self.db.get(WalletHold, payment.hold_id) if payment.hold_id else None
        ledger = []
        if hold:
            wallet = self.db.get(Wallet, hold.wallet_id)
            if wallet:
                ledger = self.db.scalars(select(LedgerEntry).where(LedgerEntry.wallet_id == wallet.id,
                    LedgerEntry.description.contains(str(hold.id)))).all()
        attempts = self.db.scalars(select(BillerAttempt).where(BillerAttempt.payment_id == payment.id)).all()
        return payment, transitions, ledger, attempts

    def daily_totals(self, day):
        if isinstance(day, datetime):
            day = (day.astimezone(EGYPT_TZ) if day.tzinfo else day.replace(tzinfo=EGYPT_TZ)).date()
        # Cairo-local day boundaries (wall-clock +1 day is DST-safe), converted to UTC
        # because Payment.created_at is stored in UTC.
        start_local = datetime.combine(day, datetime.min.time(), EGYPT_TZ)
        start = start_local.astimezone(timezone.utc)
        end = (start_local + timedelta(days=1)).astimezone(timezone.utc)
        rows = self.db.execute(select(Payment.biller_code, Payment.state,
            func.count(Payment.id), func.coalesce(func.sum(Payment.amount), 0),
            func.coalesce(func.sum(Payment.fee), 0)).where(
            Payment.created_at >= start, Payment.created_at < end).group_by(
            Payment.biller_code, Payment.state)).all()
        result = {}
        for biller, state, count, amount, fees in rows:
            item = result.setdefault(biller, {"count": 0, "amount": Decimal("0.00"),
                "fees_earned": Decimal("0.00"), "failed_count": 0, "rejected_count": 0, "unknown_count": 0})
            item["count"] += count
            item["amount"] += Decimal(amount)
            if state == PaymentStatus.COMPLETED.value: item["fees_earned"] += Decimal(fees)
            if state == PaymentStatus.FAILED.value: item["failed_count"] += count
            if state == PaymentStatus.REJECTED.value: item["rejected_count"] += count
            if state == PaymentStatus.UNKNOWN.value: item["unknown_count"] += count
        return result