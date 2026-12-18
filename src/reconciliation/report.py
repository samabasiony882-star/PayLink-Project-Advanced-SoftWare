"""Report persistence and file output (JSON + CSV discrepancy report)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Tuple

from src.reconciliation.models import ReconciliationReport

CSV_COLUMNS = (
    "type",
    "severity",
    "reference_number",
    "paylink_state",
    "paylink_amount",
    "settlement_status",
    "settlement_amount",
    "detail",
)


class ReportRepository(Protocol):
    """Integration point: persist the ``ReconciliationReport`` row (teammate's DB layer)."""

    def save(self, report: ReconciliationReport) -> None: ...


class InMemoryReportRepository:
    def __init__(self) -> None:
        self.reports: Dict[str, ReconciliationReport] = {}

    def save(self, report: ReconciliationReport) -> None:
        self.reports[report.report_id] = report

    def latest(self) -> Optional[ReconciliationReport]:
        return list(self.reports.values())[-1] if self.reports else None


def write_report_files(report: ReconciliationReport, output_dir: Path) -> Tuple[Path, Path]:
    """Write ``<date>_<biller>.json`` and ``.csv``; returns both paths."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = f"reconciliation_{report.settlement_date.isoformat()}_{report.biller_id}"

    json_path = output_dir / f"{stem}.json"
    json_path.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")

    csv_path = output_dir / f"{stem}.csv"
    rows: List[dict] = [d.to_dict() for d in report.discrepancies]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return json_path, csv_path
