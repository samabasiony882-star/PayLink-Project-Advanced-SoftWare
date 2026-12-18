"""Hard Case #5: SMS service down on a successful payment.

The payment still completes normally, SMS is retried 3 times and ends up
recorded as Undelivered, while the other channels are unaffected.
"""

from dataclasses import dataclass

import pytest

from src.events.bus import InMemoryEventBus
from src.events.events import PAYMENT_COMPLETED, payment_event
from src.notifications import templates
from src.notifications.commands import (
    CommandFactory,
    SendEmailCommand,
    SendPushCommand,
    SendSMSCommand,
)
from src.notifications.listener import PaymentNotificationListener
from src.notifications.models import (
    Channel,
    Contact,
    Notification,
    NotificationStatus,
    ProviderError,
)
from src.notifications.repository import (
    InMemoryNotificationRepository,
    SqlAlchemyNotificationRepository,
)
from src.notifications.senders import ConsoleGateway, EmailSender, PushSender, SMSSender
from src.notifications.service import NotificationDispatcher
from tests.fakes import FakeDirectory, RecordingGateway

USER = "user-1"
CONTACT = Contact(email="a@example.com", phone_number="+201000000000", push_token="tok")


@dataclass
class Payment:
    payment_id: str = "pay-1"
    reference_number: str = "PL-001"
    customer_id: str = USER
    total_amount: str = "105.00"
    current_state: str = "Initiated"


class PaymentService:
    """Stand-in for the teammate's orchestrator: completes the payment, then publishes."""

    def __init__(self, bus):
        self._bus = bus

    def complete(self, payment: Payment) -> Payment:
        payment.current_state = "Completed"
        self._bus.publish(payment_event(PAYMENT_COMPLETED, payment))
        return payment


def build(sms_gateway, email_gateway=None, push_gateway=None, contact=CONTACT, repo=None):
    repo = repo or InMemoryNotificationRepository()
    sleeps = []
    dispatcher = NotificationDispatcher(repo, sleep=sleeps.append, backoff_base_seconds=1.0)
    factory = CommandFactory(
        SMSSender(sms_gateway),
        EmailSender(email_gateway or RecordingGateway()),
        PushSender(push_gateway or RecordingGateway()),
    )
    listener = PaymentNotificationListener(
        FakeDirectory({USER: contact} if contact else {}), factory, dispatcher, repo
    )
    bus = InMemoryEventBus()
    listener.register(bus)
    return bus, repo, sleeps


def by_channel(repo, payment_id="pay-1"):
    return {n.channel: n for n in repo.list_for_payment(payment_id)}


def test_case5_sms_down_payment_completes_and_sms_undelivered_after_3_retries():
    sms = RecordingGateway(fail=True)
    email, push = RecordingGateway(), RecordingGateway()
    bus, repo, sleeps = build(sms, email, push)

    payment = PaymentService(bus).complete(Payment())  # must not raise

    # Payment completes normally despite the SMS outage.
    assert payment.current_state == "Completed"
    assert bus.failures == []

    # 1 initial attempt + 3 retries = 4 provider calls, exponential backoff between them.
    assert len(sms.calls) == 4
    assert sleeps == [1.0, 2.0, 4.0]

    notifications = by_channel(repo)
    sms_notification = notifications[Channel.SMS]
    assert sms_notification.status is NotificationStatus.UNDELIVERED
    assert sms_notification.retry_count == 3
    assert "unavailable" in sms_notification.last_error
    assert sms_notification.last_attempt_at is not None

    # Other channels are independent and delivered on the first attempt.
    assert notifications[Channel.EMAIL].status is NotificationStatus.DELIVERED
    assert notifications[Channel.PUSH].status is NotificationStatus.DELIVERED
    assert len(email.calls) == 1 and len(push.calls) == 1


def test_sms_recovers_on_second_retry_is_delivered():
    sms = RecordingGateway(fail_times=2)
    bus, repo, _ = build(sms)
    PaymentService(bus).complete(Payment())
    n = by_channel(repo)[Channel.SMS]
    assert n.status is NotificationStatus.DELIVERED
    assert n.retry_count == 2
    assert n.last_error is None
    assert len(sms.calls) == 3


def test_missing_contact_channel_recorded_undelivered_without_calling_provider():
    sms = RecordingGateway()
    bus, repo, _ = build(sms, contact=Contact(email="a@example.com"))
    PaymentService(bus).complete(Payment())
    notifications = by_channel(repo)
    assert notifications[Channel.SMS].status is NotificationStatus.UNDELIVERED
    assert notifications[Channel.SMS].retry_count == 0
    assert sms.calls == []
    assert notifications[Channel.EMAIL].status is NotificationStatus.DELIVERED


def test_unknown_user_all_channels_undelivered():
    bus, repo, _ = build(RecordingGateway(), contact=None)
    PaymentService(bus).complete(Payment())
    assert {n.status for n in repo.list_for_payment("pay-1")} == {NotificationStatus.UNDELIVERED}


def test_message_content_rendered_per_channel():
    sms, email, push = RecordingGateway(), RecordingGateway(), RecordingGateway()
    bus, _, _ = build(sms, email, push)
    PaymentService(bus).complete(Payment())
    assert sms.calls[0][0] == "+201000000000"
    assert "PL-001" in sms.calls[0][2] and "105.00 EGP" in sms.calls[0][2]
    assert email.calls[0][0] == "a@example.com"
    assert email.calls[0][1] == "Payment PL-001 completed"
    assert push.calls[0][0] == "tok"


def test_commands_execute_through_matching_sender():
    gateways = {c: RecordingGateway() for c in "sep"}
    factory = CommandFactory(
        SMSSender(gateways["s"]), EmailSender(gateways["e"]), PushSender(gateways["p"])
    )
    payload = {"reference_number": "R", "total_amount": "1", "currency": "EGP"}
    for channel, code, cls, key in [
        (Channel.SMS, templates.PAYMENT_COMPLETED_SMS, SendSMSCommand, "s"),
        (Channel.EMAIL, templates.PAYMENT_COMPLETED_EMAIL, SendEmailCommand, "e"),
        (Channel.PUSH, templates.PAYMENT_COMPLETED_PUSH, SendPushCommand, "p"),
    ]:
        command = factory.create(Notification(USER, channel, code, payload), "dest")
        assert isinstance(command, cls)
        command.execute()
        assert gateways[key].calls[0][0] == "dest"


def test_provider_error_passthrough_and_wrapping():
    class Raises:
        def __init__(self, exc):
            self.exc = exc

        def deliver(self, *args):
            raise self.exc

    with pytest.raises(ProviderError, match="SMS provider error"):
        SMSSender(Raises(ValueError("x"))).send("t", "", "b")
    with pytest.raises(ProviderError, match="direct"):
        SMSSender(Raises(ProviderError("direct"))).send("t", "", "b")


def test_console_gateway_and_template_errors():
    ConsoleGateway("SMS").deliver("to", "s", "b")
    with pytest.raises(ValueError):
        templates.render("nope", {})
    assert templates.render(templates.PAYMENT_COMPLETED_SMS, {})[1].startswith("PayLink")


def test_custom_max_retries_zero_goes_straight_to_undelivered():
    repo = InMemoryNotificationRepository()
    dispatcher = NotificationDispatcher(repo, max_retries=0, sleep=lambda s: None)
    gateway = RecordingGateway(fail=True)
    factory = CommandFactory(SMSSender(gateway), EmailSender(gateway), PushSender(gateway))
    n = Notification(USER, Channel.SMS, templates.PAYMENT_COMPLETED_SMS, {}, payment_id="p")
    status = dispatcher.dispatch(factory.create(n, "x"))
    assert status is NotificationStatus.UNDELIVERED
    assert len(gateway.calls) == 1


def test_case5_with_sqlalchemy_repository(tmp_path):
    repo = SqlAlchemyNotificationRepository.from_url(f"sqlite:///{tmp_path / 'n.db'}")
    bus, _, _ = build(RecordingGateway(fail=True), repo=repo)
    PaymentService(bus).complete(Payment())
    stored = by_channel(repo)[Channel.SMS]
    assert stored.status is NotificationStatus.UNDELIVERED
    assert stored.retry_count == 3
    assert repo.get(stored.notification_id).status is NotificationStatus.UNDELIVERED
    assert repo.get("00000000-0000-0000-0000-000000000000") is None


@pytest.mark.parametrize("blank", ["   ", "\t\n"])
def test_blank_recipient_is_undelivered_with_clear_reason(blank):
    sms = RecordingGateway()
    bus, repo, _ = build(sms, contact=Contact(email="a@example.com", phone_number=blank))
    PaymentService(bus).complete(Payment())
    n = by_channel(repo)[Channel.SMS]
    assert n.status is NotificationStatus.UNDELIVERED
    assert n.retry_count == 0
    assert n.last_error == "blank recipient address for channel SMS"
    assert sms.calls == []
    assert by_channel(repo)[Channel.EMAIL].status is NotificationStatus.DELIVERED


def test_empty_string_recipient_is_missing():
    contact = Contact(email="a@example.com", phone_number="")
    bus, repo, _ = build(RecordingGateway(), contact=contact)
    PaymentService(bus).complete(Payment())
    assert by_channel(repo)[Channel.SMS].last_error == "no recipient address for channel SMS"


def test_recipient_is_stripped_before_sending():
    email = RecordingGateway()
    bus, _, _ = build(
        RecordingGateway(), email, contact=Contact(email="  a@example.com ", phone_number="1")
    )
    PaymentService(bus).complete(Payment())
    assert email.calls[0][0] == "a@example.com"
