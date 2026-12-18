from decimal import Decimal
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker

from src.database import Base
from src.wallet.models import User, Wallet, LedgerEntry, WalletHold
from src.payments.models import Payment
from src.payments.schemas import PaymentCreate, UnifiedPaymentResponse
from src.payments.service import PaymentService
from src.payments.billers import BillerAdapter, register_biller

class SuccessfulBiller(BillerAdapter):
    async def inquire(self, request):
        return {"status": "OK"}
    async def pay(self, request):
        return UnifiedPaymentResponse(status="SUCCESS", message="Paid", biller_transaction_id="TX-TEST")

class PendingBiller(BillerAdapter):
    async def inquire(self, request):
        return {}
    async def pay(self, request):
        return UnifiedPaymentResponse(status="PENDING", message="Accepted; awaiting callback")

@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    session = factory()
    user = User(full_name="Test Customer", email="customer@test.local")
    session.add(user)
    session.flush()
    session.add(Wallet(user_id=user.id, balance=Decimal("100.00")))
    session.commit()
    yield session, user.id
    session.close()
    Base.metadata.drop_all(engine)


def request(user_id, key="idem-1", amount="20.00", biller="TEST"):
    return PaymentCreate(customer_id=user_id, biller_code=biller,
        service_category="Electricity", customer_data={"account": "123"},
        bill_reference="BILL-1", amount=Decimal(amount), idempotency_key=key)


def test_duplicate_idempotency_creates_one_payment_and_one_debit(db):
    session, user_id = db
    register_biller("TEST", SuccessfulBiller())
    service = PaymentService(session)
    first = service.create_payment(request(user_id))
    second = service.create_payment(request(user_id))
    assert first.id == second.id
    assert first.state == "Completed"
    assert session.scalar(select(func.count(Payment.id))) == 1
    assert session.scalar(select(func.count(LedgerEntry.id)).where(LedgerEntry.entry_type == "DEBIT")) == 1


def test_payment_limit_rejects_without_holding_funds(db):
    session, user_id = db
    result = PaymentService(session).create_payment(request(user_id, amount="4.99"))
    assert result.state == "Rejected"
    assert result.hold_id is None
    assert session.scalar(select(func.count(WalletHold.id))) == 0


def test_pending_topup_callback_completes_and_captures_once(db):
    session, user_id = db
    register_biller("TOPUPNET", PendingBiller())
    payload = request(user_id, key="topup-1", biller="TOPUPNET")
    payload.service_category = "Mobile Top-up"
    payment = PaymentService(session).create_payment(payload)
    assert payment.state == "SentToBiller"
    PaymentService(session).process_callback(payment.payment_reference, "success", "TOPUP-TX")
    PaymentService(session).process_callback(payment.payment_reference, "success", "TOPUP-TX")
    session.refresh(payment)
    assert payment.state == "Completed"
    assert session.scalar(select(func.count(LedgerEntry.id)).where(LedgerEntry.entry_type == "DEBIT")) == 1


def test_unknown_biller_keeps_hold_reserved(db):
    session, user_id = db
    payment = PaymentService(session).create_payment(request(user_id, biller="NOT-REGISTERED"))
    assert payment.state == "Unknown"
    hold = session.get(WalletHold, payment.hold_id)
    assert hold.status == "ACTIVE"
