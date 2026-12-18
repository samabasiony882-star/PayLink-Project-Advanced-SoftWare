"""Manual / cron entry point: publish a ``reconciliation.requested`` event.

    python -m src.reconciliation.cli --biller-id B1 --biller-code ELEC --date 2026-12-16

Uses ``REDIS_URL`` (default redis://localhost:6379/0). Cron example (02:00 Cairo):
    0 2 * * * cd /opt/paylink && python -m src.reconciliation.cli --biller-id B1 \\
        --biller-code ELEC --date $(date -d yesterday +\\%F)
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date

from src.events.events import RECONCILIATION_REQUESTED, Event


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Request a nightly reconciliation run")
    parser.add_argument("--biller-id", required=True)
    parser.add_argument("--biller-code", required=True)
    parser.add_argument("--date", required=True, help="Settlement date YYYY-MM-DD")
    args = parser.parse_args(argv)
    date.fromisoformat(args.date)  # validate early

    import redis  # imported lazily so the module is importable without Redis installed

    from src.events.bus import RedisStreamEventBus

    client = redis.Redis.from_url(
        os.environ.get("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True
    )
    bus = RedisStreamEventBus(client, stream=os.environ.get("EVENT_STREAM", "paylink.events"))
    ok = bus.publish(
        Event(
            RECONCILIATION_REQUESTED,
            {
                "biller_id": args.biller_id,
                "biller_code": args.biller_code,
                "settlement_date": args.date,
            },
        )
    )
    print("published" if ok else "FAILED to publish")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
