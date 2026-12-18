"""Nightly reconciliation job + event listener.

Flow: ``reconciliation.requested`` event (published by cron / scheduler at night)
-> locate ``<SETTLEMENT_DIR>/settlement_<YYYY-MM-DD>_<biller_code>.csv`` -> parse ->
compare -> persist report + write JSON/CSV files.

ASSUMPTION (event payload): ``{"biller_id", "biller_code", "settlement_date": "YYYY-MM-DD"}``.
ASSUMPTION (file naming): ``settlement_<YYYY-MM-DD>_<biller_code>.csv``.
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path
from typing import Optional

from src.events.events import RECONCILIATION_REQUESTED, Event
from src.reconciliation.comparator import SettlementComparator
from src.reconciliation.models import ReconciliationReport
from src.reconciliation.parser import parse_settlement_file
from src.reconciliation.report import ReportRepository, write_report_files

logger = logging.getLogger(__name__)


class ReconciliationJob:
    def __init__(
        self,
        comparator: SettlementComparator,
        reports: ReportRepository,
        settlement_dir: Path,
        report_dir: Path,
    ) -> None:
        self._comparator = comparator
        self._reports = reports
        self._settlement_dir = Path(settlement_dir)
        self._report_dir = Path(report_dir)

    def settlement_path(self, settlement_date: date, biller_code: str) -> Path:
        return self._settlement_dir / f"settlement_{settlement_date.isoformat()}_{biller_code}.csv"

    def run(
        self, biller_id: str, biller_code: str, settlement_date: date, path: Optional[Path] = None
    ) -> ReconciliationReport:
        file_path = Path(path) if path else self.settlement_path(settlement_date, biller_code)
        records, errors = parse_settlement_file(file_path)
        report = self._comparator.compare(
            biller_id, biller_code, settlement_date, records, parse_errors=errors
        )
        self._reports.save(report)
        write_report_files(report, self._report_dir)
        logger.info(
            "Reconciliation %s: %d checked, %d discrepancies",
            report.report_id,
            report.total_records_checked,
            report.discrepancies_count,
        )
        return report


class ReconciliationListener:
    def __init__(self, job: ReconciliationJob) -> None:
        self._job = job

    def register(self, bus) -> None:
        bus.subscribe(RECONCILIATION_REQUESTED, self.on_reconciliation_requested)

    def on_reconciliation_requested(self, event: Event) -> None:
        payload = event.payload
        self._job.run(
            biller_id=payload["biller_id"],
            biller_code=payload["biller_code"],
            settlement_date=date.fromisoformat(payload["settlement_date"]),
        )
