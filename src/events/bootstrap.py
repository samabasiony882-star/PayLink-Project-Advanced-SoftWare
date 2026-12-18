"""Wiring helper: builds the bus and registers all listeners.

Integration point (FastAPI): in the app lifespan call ``build_bus_from_env()``,
register the listeners, call ``start_background_consumer(bus)`` and store ``bus``
where the payment orchestrator can reach it.
"""

from __future__ import annotations

import logging
import os
from typing import Iterable, Union

from src.events.bus import EventBus, InMemoryEventBus, RedisStreamEventBus

logger = logging.getLogger(__name__)


def build_bus_from_env() -> Union[RedisStreamEventBus, InMemoryEventBus]:
    url = os.environ.get("REDIS_URL")
    if not url:
        logger.warning("REDIS_URL not set; using in-memory event bus")
        return InMemoryEventBus()
    import redis

    client = redis.Redis.from_url(url, decode_responses=True)
    return RedisStreamEventBus(
        client,
        stream=os.environ.get("EVENT_STREAM", "paylink.events"),
        group=os.environ.get("EVENT_CONSUMER_GROUP", "paylink-workers"),
        consumer=os.environ.get("HOSTNAME", "worker-1"),
    )


def register_listeners(bus: EventBus, listeners: Iterable) -> None:
    for listener in listeners:
        listener.register(bus)
