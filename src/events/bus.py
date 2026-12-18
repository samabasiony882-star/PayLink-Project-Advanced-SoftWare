"""Event bus implementations (Observer pattern).

Two interchangeable buses share the same interface:

* ``InMemoryEventBus``   - synchronous dispatch; used in unit tests and as a
  fallback when Redis is not configured.
* ``RedisStreamEventBus`` - publishes to a Redis Stream; a consumer group
  dispatches to the same subscribed handlers.

Both guarantee the key requirement: **a failing listener (or a broker outage)
never propagates an exception to the publisher**, so a payment is never failed
because of a notification / reconciliation problem.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Protocol

from src.events.events import WILDCARD, Event

logger = logging.getLogger(__name__)

Handler = Callable[[Event], None]


class EventBus(Protocol):
    def subscribe(self, event_type: str, handler: Handler) -> None: ...

    def publish(self, event: Event) -> bool: ...


@dataclass
class HandlerFailure:
    event: Event
    handler_name: str
    error: str


@dataclass(frozen=True)
class DeadLetter:
    """One entry of the dead-letter stream, decoded for inspection."""

    dlq_id: str  # id of the entry in the DLQ stream (use this to replay it)
    source_id: str  # id the message had in the main stream
    reason: str  # failing listener names, or "malformed event"
    raw_event: str  # original JSON exactly as it was published
    event: Optional[Event]  # None when ``raw_event`` could not be parsed

    @property
    def payload(self) -> Optional[Dict[str, Any]]:
        return None if self.event is None else self.event.payload

    @property
    def replayable(self) -> bool:
        return self.event is not None


@dataclass
class ReplayResult:
    replayed: Dict[str, str] = field(default_factory=dict)  # dlq_id -> new main-stream id
    skipped: Dict[str, str] = field(default_factory=dict)  # dlq_id -> why it was not replayed


class _HandlerRegistry:
    """Observer registry shared by both bus implementations."""

    def __init__(self) -> None:
        self._handlers: Dict[str, List[Handler]] = defaultdict(list)
        self.failures: List[HandlerFailure] = []

    def subscribe(self, event_type: str, handler: Handler) -> None:
        if handler not in self._handlers[event_type]:
            self._handlers[event_type].append(handler)

    def handlers_for(self, event_type: str) -> List[Handler]:
        return list(self._handlers.get(event_type, [])) + list(self._handlers.get(WILDCARD, []))

    def dispatch(self, event: Event) -> List[HandlerFailure]:
        """Call every listener; isolate and record each failure."""
        failed: List[HandlerFailure] = []
        for handler in self.handlers_for(event.event_type):
            try:
                handler(event)
            except Exception as exc:  # noqa: BLE001 - listeners must never break the bus
                name = getattr(handler, "__qualname__", repr(handler))
                logger.exception("Listener %s failed on %s", name, event.event_type)
                failure = HandlerFailure(event=event, handler_name=name, error=str(exc))
                failed.append(failure)
                self.failures.append(failure)
        return failed


class InMemoryEventBus:
    def __init__(self) -> None:
        self._registry = _HandlerRegistry()

    @property
    def failures(self) -> List[HandlerFailure]:
        return self._registry.failures

    def subscribe(self, event_type: str, handler: Handler) -> None:
        self._registry.subscribe(event_type, handler)

    def publish(self, event: Event) -> bool:
        self._registry.dispatch(event)
        return True


class RedisStreamEventBus:
    """Redis Streams backed bus.

    ``client`` is a ``redis.Redis(decode_responses=True)`` instance (injected so
    tests can pass a fake). Events that a listener fails on are copied to a
    dead-letter stream for later inspection and then acknowledged, so one
    poison event cannot block the consumer group.
    """

    def __init__(
        self,
        client: Any,
        stream: str = "paylink.events",
        group: str = "paylink-workers",
        consumer: str = "worker-1",
        maxlen: int = 100_000,
    ) -> None:
        self._client = client
        self.stream = stream
        self.dead_letter_stream = f"{stream}.dlq"
        self.group = group
        self.consumer = consumer
        self._maxlen = maxlen
        self._registry = _HandlerRegistry()
        self._group_ready = False

    @property
    def failures(self) -> List[HandlerFailure]:
        return self._registry.failures

    def subscribe(self, event_type: str, handler: Handler) -> None:
        self._registry.subscribe(event_type, handler)

    # -- producer ---------------------------------------------------------
    def publish(self, event: Event) -> bool:
        """Append the event to the stream. Returns False (never raises) if the
        broker is unavailable, so the calling payment flow is unaffected."""
        try:
            self._client.xadd(
                self.stream, {"event": event.to_json()}, maxlen=self._maxlen, approximate=True
            )
            return True
        except Exception:  # noqa: BLE001
            logger.exception("Could not publish %s to Redis; event dropped", event.event_type)
            return False

    # -- consumer ---------------------------------------------------------
    def _ensure_group(self) -> None:
        if self._group_ready:
            return
        try:
            self._client.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except Exception as exc:  # noqa: BLE001
            if "BUSYGROUP" not in str(exc):
                raise
        self._group_ready = True

    def consume_once(self, count: int = 10, block_ms: int = 1000) -> int:
        """Read up to ``count`` new events and dispatch them. Returns how many
        were processed."""
        self._ensure_group()
        response = self._client.xreadgroup(
            self.group, self.consumer, {self.stream: ">"}, count=count, block=block_ms
        )
        processed = 0
        for _stream, messages in response or []:
            for message_id, fields in messages:
                self._handle_message(message_id, fields)
                processed += 1
        return processed

    def _handle_message(self, message_id: str, fields: Dict[str, str]) -> None:
        try:
            event = Event.from_json(fields["event"])
        except Exception:  # noqa: BLE001
            logger.exception("Malformed event %s moved to dead-letter stream", message_id)
            self._dead_letter(message_id, fields, "malformed event")
        else:
            failed = self._registry.dispatch(event)
            if failed:
                self._dead_letter(message_id, fields, "; ".join(f.handler_name for f in failed))
        self._client.xack(self.stream, self.group, message_id)

    # -- dead-letter inspection & replay -----------------------------------
    def dead_letter_count(self) -> int:
        return int(self._client.xlen(self.dead_letter_stream))

    def list_dead_letters(self, count: int = 100) -> List[DeadLetter]:
        """Oldest-first view of the DLQ, including payload and failure reason."""
        entries = self._client.xrange(self.dead_letter_stream, "-", "+", count=count)
        return [self._to_dead_letter(dlq_id, fields) for dlq_id, fields in entries]

    def get_dead_letter(self, dlq_id: str) -> Optional[DeadLetter]:
        entries = self._client.xrange(self.dead_letter_stream, dlq_id, dlq_id, count=1)
        if not entries:
            return None
        return self._to_dead_letter(*entries[0])

    def replay_dead_letter(self, dlq_id: str) -> str:
        """Re-publish one DLQ entry to the main stream, then remove it from the DLQ.

        Returns the new main-stream message id. Raises ``KeyError`` if the entry
        does not exist and ``ValueError`` if it is malformed (cannot be replayed).
        The event is appended *before* the DLQ entry is deleted, so a crash in
        between can duplicate but never lose it.

        NOTE: the event is dispatched to *all* subscribed listeners again, not just
        the one that failed, and keeps its original ``event_id`` - listeners that
        are not idempotent should de-duplicate on ``event_id``.
        """
        entry = self.get_dead_letter(dlq_id)
        if entry is None:
            raise KeyError(f"No dead-letter entry {dlq_id}")
        if not entry.replayable:
            raise ValueError(f"Dead-letter entry {dlq_id} is malformed and cannot be replayed")
        new_id = self._client.xadd(
            self.stream, {"event": entry.raw_event}, maxlen=self._maxlen, approximate=True
        )
        self._client.xdel(self.dead_letter_stream, dlq_id)
        return new_id

    def replay_dead_letters(
        self, dlq_ids: Optional[Iterable[str]] = None, limit: int = 100
    ) -> ReplayResult:
        """Replay several entries (``dlq_ids``) or, by default, up to ``limit`` oldest ones.

        Never raises for a single bad entry: it is reported under ``skipped``.
        """
        result = ReplayResult()
        ids = (
            list(dlq_ids)
            if dlq_ids is not None
            else [d.dlq_id for d in self.list_dead_letters(limit)]
        )
        for dlq_id in ids:
            try:
                result.replayed[dlq_id] = self.replay_dead_letter(dlq_id)
            except (KeyError, ValueError) as exc:
                result.skipped[dlq_id] = str(exc.args[0]) if exc.args else repr(exc)
        return result

    @staticmethod
    def _to_dead_letter(dlq_id: str, fields: Dict[str, str]) -> DeadLetter:
        raw = fields.get("event", "")
        try:
            event: Optional[Event] = Event.from_json(raw)
        except Exception:  # noqa: BLE001
            event = None
        return DeadLetter(
            dlq_id=dlq_id,
            source_id=fields.get("source_id", ""),
            reason=fields.get("reason", ""),
            raw_event=raw,
            event=event,
        )

    def _dead_letter(self, message_id: str, fields: Dict[str, str], reason: str) -> None:
        try:
            self._client.xadd(
                self.dead_letter_stream,
                {"event": fields.get("event", ""), "source_id": message_id, "reason": reason},
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not write to dead-letter stream")


def start_background_consumer(
    bus: RedisStreamEventBus, poll_ms: int = 1000
) -> "tuple[threading.Thread, threading.Event]":
    """Run ``bus.consume_once`` in a daemon thread (service-based monolith).

    Integration point: call from the FastAPI lifespan on startup and set the
    returned ``threading.Event`` on shutdown.
    """
    stop = threading.Event()

    def _loop() -> None:
        while not stop.is_set():
            try:
                bus.consume_once(block_ms=poll_ms)
            except Exception:  # noqa: BLE001 - broker hiccup; back off and retry
                logger.exception("Event consumer error; retrying")
                stop.wait(2.0)

    thread = threading.Thread(target=_loop, name="paylink-event-consumer", daemon=True)
    thread.start()
    return thread, stop
