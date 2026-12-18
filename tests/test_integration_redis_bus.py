"""RedisStreamEventBus (over FakeRedis) wired to the real listeners."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from src.events.bus import RedisStreamEventBus
from src.events.events import PAYMENT_COMPLETED, RECONCILIATION_REQUESTED, Event
from src.events.payment_adapter import payment_event_from_member2, to_payment_record
from src.notifications.commands import CommandFactory
from src.notifications.listener import PaymentNotificationListener
from src.notifications.models import Channel, Contact, NotificationStatus
from src.notifications.repository import InMemoryNotificationRepository
from src.notifications.senders import EmailSender, PushSender, SMSSender
from src.notifications.service import NotificationDispatcher
from src.reconciliation.comparator import SettlementComparator
from src.reconciliation.job import ReconciliationJob, ReconciliationListener
from src.reconciliation.models import DiscrepancyType
from src.reconciliation.report import InMemoryReportRepository
from tests.fakes import FakeDirectory, FakePaymentReader, FakeRedis, RecordingGateway

HEADER = "transaction_reference,biller_code,amount,currency,status\n"


def member2_payment(**overrides):
    base = dict(
        payment_id=uuid4(),
        payment_reference="PL-900",
        state="Completed",
        customer_id=uuid4(),
        total_amount="105.00",
        bill_amount="100.00",
        biller_code="ELEC",
        created_at=date(2026, 12, 16),
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_payment_completed_over_redis_bus_sms_down_ends_undelivered():
    payment = member2_payment()
    repo = InMemoryNotificationRepository()
    sms, email = RecordingGateway(fail=True), RecordingGateway()
    factory = CommandFactory(SMSSender(sms), EmailSender(email), PushSender(RecordingGateway()))
    listener = PaymentNotificationListener(
        FakeDirectory(
            {str(payment.customer_id): Contact("a@example.com", "+201000000000", "tok")}
        ),
        factory,
        NotificationDispatcher(repo, sleep=lambda s: None),
        repo,
    )
    bus = RedisStreamEventBus(FakeRedis())
    listener.register(bus)

    # The payment flow only publishes; nothing is delivered until the consumer runs.
    assert bus.publish(payment_event_from_member2(PAYMENT_COMPLETED, payment)) is True
    assert repo.list_for_payment(str(payment.payment_id)) == []

    assert bus.consume_once() == 1

    by_channel = {n.channel: n for n in repo.list_for_payment(str(payment.payment_id))}
    assert by_channel[Channel.SMS].status is NotificationStatus.UNDELIVERED
    assert by_channel[Channel.SMS].retry_count == 3
    assert len(sms.calls) == 4
    assert by_channel[Channel.EMAIL].status is NotificationStatus.DELIVERED
    assert bus.dead_letter_count() == 0  # provider outage is handled, not dead-lettered


def test_reconciliation_over_redis_bus_flags_failed_but_settled(tmp_path):
    settlement_dir, report_dir = tmp_path / "in", tmp_path / "out"
    settlement_dir.mkdir()
    (settlement_dir / "settlement_2026-12-16_ELEC.csv").write_text(
        HEADER + "PL-900,ELEC,100.00,EGP,SETTLED\n", encoding="utf-8"
    )
    failed = member2_payment(state="FAILED")
    reader = FakePaymentReader([to_payment_record(failed)])
    reports = InMemoryReportRepository()
    job = ReconciliationJob(SettlementComparator(reader), reports, settlement_dir, report_dir)

    bus = RedisStreamEventBus(FakeRedis())
    ReconciliationListener(job).register(bus)
    bus.publish(
        Event(
            RECONCILIATION_REQUESTED,
            {"biller_id": "b1", "biller_code": "ELEC", "settlement_date": "2026-12-16"},
        )
    )
    assert bus.consume_once() == 1

    (found,) = reports.latest().discrepancies
    assert found.type is DiscrepancyType.FAILED_IN_PAYLINK_SETTLED
    assert found.paylink_amount == Decimal("100.00")
    assert (report_dir / "reconciliation_2026-12-16_b1.json").exists()


def test_failed_reconciliation_is_dead_lettered_then_replayed_after_file_arrives(tmp_path):
    settlement_dir, report_dir = tmp_path / "in", tmp_path / "out"
    settlement_dir.mkdir()
    reports = InMemoryReportRepository()
    job = ReconciliationJob(
        SettlementComparator(FakePaymentReader([])), reports, settlement_dir, report_dir
    )
    bus = RedisStreamEventBus(FakeRedis())
    ReconciliationListener(job).register(bus)
    bus.publish(
        Event(
            RECONCILIATION_REQUESTED,
            {"biller_id": "b1", "biller_code": "ELEC", "settlement_date": "2026-12-16"},
        )
    )

    bus.consume_once()  # settlement file is not there yet
    (dead,) = bus.list_dead_letters()
    assert "on_reconciliation_requested" in dead.reason
    assert dead.payload["biller_code"] == "ELEC"
    assert reports.latest() is None

    # The fix: the file is delivered. Replay the dead letter.
    (settlement_dir / "settlement_2026-12-16_ELEC.csv").write_text(HEADER, encoding="utf-8")
    assert bus.replay_dead_letters().replayed
    bus.consume_once()

    assert reports.latest() is not None
    assert bus.dead_letter_count() == 0
