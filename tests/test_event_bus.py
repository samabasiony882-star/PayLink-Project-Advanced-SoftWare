import pytest

from src.events.bootstrap import build_bus_from_env, register_listeners
from src.events.bus import InMemoryEventBus, RedisStreamEventBus, start_background_consumer
from src.events.events import PAYMENT_COMPLETED, WILDCARD, Event, payment_event
from tests.fakes import FakeRedis


def test_event_json_roundtrip():
    event = Event(PAYMENT_COMPLETED, {"payment_id": "p1"})
    assert Event.from_json(event.to_json()) == event


def test_payment_event_builder():
    class P:
        payment_id = "pid"
        reference_number = "REF1"
        customer_id = "cust"
        total_amount = 10

    event = payment_event(PAYMENT_COMPLETED, P())
    assert event.payload["currency"] == "EGP"
    assert event.payload["reference_number"] == "REF1"


def test_failing_listener_does_not_stop_others_or_raise():
    bus = InMemoryEventBus()
    seen = []

    def bad(_event):
        raise RuntimeError("boom")

    bus.subscribe(PAYMENT_COMPLETED, bad)
    bus.subscribe(PAYMENT_COMPLETED, bad)  # duplicate subscription is ignored
    bus.subscribe(PAYMENT_COMPLETED, lambda e: seen.append(e.event_id))
    bus.subscribe(WILDCARD, lambda e: seen.append("wild"))

    assert bus.publish(Event(PAYMENT_COMPLETED, {})) is True
    assert len(seen) == 2
    assert len(bus.failures) == 1
    assert bus.failures[0].error == "boom"


def test_redis_bus_publish_consume_ack():
    redis = FakeRedis()
    bus = RedisStreamEventBus(redis)
    received = []
    bus.subscribe(PAYMENT_COMPLETED, received.append)

    assert bus.publish(Event(PAYMENT_COMPLETED, {"x": 1}))
    assert bus.consume_once() == 1
    assert received[0].payload == {"x": 1}
    assert redis.acked == ["1-0"]
    assert bus.consume_once() == 0  # nothing new; group already exists (BUSYGROUP path)


def test_redis_bus_publish_swallows_broker_outage():
    bus = RedisStreamEventBus(FakeRedis(fail_xadd=True))
    assert bus.publish(Event(PAYMENT_COMPLETED, {})) is False


def test_redis_bus_dead_letters_failed_and_malformed_events():
    redis = FakeRedis()
    bus = RedisStreamEventBus(redis)

    def bad(_event):
        raise RuntimeError("boom")

    bus.subscribe(PAYMENT_COMPLETED, bad)
    bus.publish(Event(PAYMENT_COMPLETED, {}))
    redis.xadd(bus.stream, {"event": "not json"})
    assert bus.consume_once() == 2
    assert len(redis.streams[bus.dead_letter_stream]) == 2
    assert len(redis.acked) == 2


def test_redis_bus_consume_group_error_propagates():
    class Broken(FakeRedis):
        def xgroup_create(self, *a, **k):
            raise RuntimeError("WRONGTYPE")

    with pytest.raises(RuntimeError):
        RedisStreamEventBus(Broken()).consume_once()


def test_background_consumer_processes_and_stops():
    import threading

    redis = FakeRedis()
    bus = RedisStreamEventBus(redis)
    done = threading.Event()
    bus.subscribe(PAYMENT_COMPLETED, lambda e: done.set())
    bus.publish(Event(PAYMENT_COMPLETED, {}))
    thread, stop = start_background_consumer(bus, poll_ms=10)
    assert done.wait(2)
    stop.set()
    thread.join(2)
    assert not thread.is_alive()


def test_bootstrap(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    bus = build_bus_from_env()
    assert isinstance(bus, InMemoryEventBus)

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    assert isinstance(build_bus_from_env(), RedisStreamEventBus)

    calls = []

    class L:
        def register(self, b):
            calls.append(b)

    register_listeners(bus, [L(), L()])
    assert calls == [bus, bus]


# ---- dead-letter inspection & replay -------------------------------------


def _bus_with_dead_letters():
    """Bus with one listener-failure entry and one malformed entry in the DLQ."""
    redis = FakeRedis()
    bus = RedisStreamEventBus(redis)
    state = {"broken": True}
    seen = []

    def flaky(event):
        if state["broken"]:
            raise RuntimeError("boom")
        seen.append(event)

    bus.subscribe(PAYMENT_COMPLETED, flaky)
    bus.publish(Event(PAYMENT_COMPLETED, {"payment_id": "p1"}))
    redis.xadd(bus.stream, {"event": "not json"})
    bus.consume_once()
    return redis, bus, state, seen


def test_list_dead_letters_shows_payload_and_reason():
    redis, bus, _, _ = _bus_with_dead_letters()
    assert bus.dead_letter_count() == 2

    good, bad = bus.list_dead_letters()
    assert good.payload == {"payment_id": "p1"}
    assert good.event.event_type == PAYMENT_COMPLETED
    assert good.reason.endswith("flaky")
    assert good.source_id == "1-0"
    assert good.replayable

    assert bad.payload is None and bad.event is None
    assert bad.reason == "malformed event"
    assert bad.raw_event == "not json"
    assert not bad.replayable

    assert len(bus.list_dead_letters(count=1)) == 1


def test_get_dead_letter_found_and_missing():
    _, bus, _, _ = _bus_with_dead_letters()
    first = bus.list_dead_letters()[0]
    assert bus.get_dead_letter(first.dlq_id) == first
    assert bus.get_dead_letter("999-0") is None


def test_replay_dead_letter_after_fix_reprocesses_and_removes_from_dlq():
    redis, bus, state, seen = _bus_with_dead_letters()
    entry = bus.list_dead_letters()[0]

    state["broken"] = False  # "the fix"
    new_id = bus.replay_dead_letter(entry.dlq_id)

    assert new_id in [i for i, _ in redis.streams[bus.stream]]
    assert bus.get_dead_letter(entry.dlq_id) is None
    assert bus.dead_letter_count() == 1  # only the malformed one is left

    assert bus.consume_once() == 1
    assert [e.payload for e in seen] == [{"payment_id": "p1"}]
    assert seen[0].event_id == Event.from_json(entry.raw_event).event_id  # id preserved
    assert bus.dead_letter_count() == 1  # replay succeeded, nothing new dead-lettered


def test_replay_dead_letter_errors():
    _, bus, _, _ = _bus_with_dead_letters()
    malformed = bus.list_dead_letters()[1]
    with pytest.raises(ValueError, match="malformed"):
        bus.replay_dead_letter(malformed.dlq_id)
    with pytest.raises(KeyError):
        bus.replay_dead_letter("999-0")
    assert bus.dead_letter_count() == 2  # failed replays remove nothing


def test_replay_dead_letters_batch_reports_skipped():
    redis, bus, state, seen = _bus_with_dead_letters()
    state["broken"] = False
    good, bad = bus.list_dead_letters()

    result = bus.replay_dead_letters([good.dlq_id, bad.dlq_id, "999-0"])
    assert list(result.replayed) == [good.dlq_id]
    assert "malformed" in result.skipped[bad.dlq_id]
    assert "No dead-letter entry" in result.skipped["999-0"]

    # default form replays whatever is replayable and honours ``limit``
    redis2, bus2, state2, _ = _bus_with_dead_letters()
    state2["broken"] = False
    assert bus2.replay_dead_letters(limit=1).replayed  # first entry only
    assert bus2.dead_letter_count() == 1


def test_replay_still_failing_listener_returns_to_dlq():
    _, bus, _, _ = _bus_with_dead_letters()  # listener still broken
    entry = bus.list_dead_letters()[0]
    bus.replay_dead_letter(entry.dlq_id)
    bus.consume_once()
    assert bus.dead_letter_count() == 2  # malformed + the re-failed event
