"""Hard Case #7: a transaction present in the nightly settlement file but marked
Failed in PayLink must appear in the reconciliation report for review."""

import csv
import json
from datetime import date
from decimal import Decimal

import pytest

from src.events.bus import InMemoryEventBus
from src.events.events import RECONCILIATION_REQUESTED, Event
from src.reconciliation.comparator import SettlementComparator
from src.reconciliation.job import ReconciliationJob, ReconciliationListener
from src.reconciliation.models import (
    DiscrepancyType,
    PaymentRecord,
    ReportStatus,
    Severity,
)
from src.reconciliation.parser import (
    SettlementFileError,
    parse_settlement_csv,
    parse_settlement_file,
)
from src.reconciliation.report import InMemoryReportRepository
from tests.fakes import FakeLedger, FakePaymentReader

DAY = date(2026, 12, 16)
HEADER = "transaction_reference,biller_code,amount,currency,status\n"


def payment(ref, state, amount="100.00", total="105.00", biller="ELEC", pid=None):
    return PaymentRecord(
        payment_id=pid or f"id-{ref}",
        reference_number=ref,
        biller_code=biller,
        bill_amount=Decimal(amount),
        total_amount=Decimal(total),
        current_state=state,
        payment_date=DAY,
    )


def compare(csv_body, payments, ledger=None):
    records, errors = parse_settlement_csv(HEADER + csv_body)
    comparator = SettlementComparator(FakePaymentReader(payments), ledger)
    return comparator.compare("biller-1", "ELEC", DAY, records, errors)


def types(report):
    return {(d.reference_number, d.type) for d in report.discrepancies}


def test_case7_failed_in_paylink_but_in_settlement_file_is_reported_for_review():
    report = compare(
        "PL-100,ELEC,100.00,EGP,SETTLED\nPL-101,ELEC,100.00,EGP,SETTLED\n",
        [payment("PL-100", "Completed"), payment("PL-101", "Failed")],
    )

    assert report.total_records_checked == 2
    assert report.discrepancies_count == 1
    found = report.discrepancies[0]
    assert found.type is DiscrepancyType.FAILED_IN_PAYLINK_SETTLED
    assert found.reference_number == "PL-101"
    assert found.severity is Severity.HIGH
    assert found.paylink_state == "Failed"
    assert found.settlement_status == "SETTLED"
    assert "review required" in found.detail
    assert report.report_summary["requires_review"] == ["PL-101"]
    assert report.status is ReportStatus.GENERATED


def test_case7_end_to_end_via_event_writes_report_files(tmp_path):
    settlement_dir, report_dir = tmp_path / "in", tmp_path / "out"
    settlement_dir.mkdir()
    (settlement_dir / "settlement_2026-12-16_ELEC.csv").write_text(
        HEADER + "PL-101,ELEC,100.00,EGP,SETTLED\n", encoding="utf-8"
    )
    reports = InMemoryReportRepository()
    job = ReconciliationJob(
        SettlementComparator(FakePaymentReader([payment("PL-101", "Failed")])),
        reports,
        settlement_dir,
        report_dir,
    )
    bus = InMemoryEventBus()
    ReconciliationListener(job).register(bus)

    bus.publish(
        Event(
            RECONCILIATION_REQUESTED,
            {"biller_id": "biller-1", "biller_code": "ELEC", "settlement_date": "2026-12-16"},
        )
    )

    assert bus.failures == []
    report = reports.latest()
    assert report.discrepancies[0].type is DiscrepancyType.FAILED_IN_PAYLINK_SETTLED

    data = json.loads((report_dir / "reconciliation_2026-12-16_biller-1.json").read_text())
    assert data["discrepancies_count"] == 1
    assert data["discrepancies"][0]["reference_number"] == "PL-101"
    assert data["discrepancies"][0]["type"] == "FailedInPayLinkButSettled"

    with (report_dir / "reconciliation_2026-12-16_biller-1.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert [r["reference_number"] for r in rows] == ["PL-101"]


def test_clean_settlement_produces_no_discrepancies():
    report = compare(
        "A,ELEC,100.00,EGP,SETTLED\nB,ELEC,100.00,EGP,REJECTED\nC,ELEC,100.00,EGP,REVERSED\n",
        [payment("A", "Completed"), payment("B", "Failed"), payment("C", "Refunded")],
    )
    assert report.discrepancies_count == 0


def test_other_discrepancy_types():
    report = compare(
        "UNK,ELEC,10.00,EGP,SETTLED\n"
        "AMT,ELEC,90.00,EGP,SETTLED\n"
        "STA,ELEC,100.00,EGP,REJECTED\n"
        "DUP,ELEC,100.00,EGP,SETTLED\n"
        "DUP,ELEC,100.00,EGP,SETTLED\n",
        [
            payment("AMT", "Completed"),
            payment("STA", "Completed"),
            payment("DUP", "Completed"),
            payment("GONE", "Completed"),
            payment("PEND", "SentToBiller"),
            payment("UNKN", "Unknown"),
            payment("FAILED_NOT_IN_FILE", "Failed"),
            payment("OTHER_BILLER", "Completed", biller="WATER"),
        ],
    )
    assert types(report) == {
        ("UNK", DiscrepancyType.MISSING_IN_PAYLINK),
        ("AMT", DiscrepancyType.AMOUNT_MISMATCH),
        ("STA", DiscrepancyType.STATUS_MISMATCH),
        ("DUP", DiscrepancyType.DUPLICATE_IN_SETTLEMENT),
        ("GONE", DiscrepancyType.MISSING_IN_SETTLEMENT),
        ("PEND", DiscrepancyType.PENDING_NOT_SETTLED),
        ("UNKN", DiscrepancyType.PENDING_NOT_SETTLED),
    }
    # High severity items sort before medium ones.
    severities = [d.severity for d in report.discrepancies]
    assert severities == sorted(severities, key=lambda s: ["High", "Medium", "Low"].index(s.value))
    assert report.total_records_checked == 4  # UNK, AMT, STA, DUP (deduplicated)


def test_ledger_mismatch_for_completed_payment():
    report = compare(
        "A,ELEC,100.00,EGP,SETTLED\nB,ELEC,100.00,EGP,SETTLED\n",
        [payment("A", "Completed", pid="pa"), payment("B", "Completed", pid="pb")],
        ledger=FakeLedger({"pa": Decimal("105.00"), "pb": Decimal("100.00")}),
    )
    assert types(report) == {("B", DiscrepancyType.LEDGER_MISMATCH)}


def test_parser_reports_bad_rows_and_keeps_good_ones():
    records, errors = parse_settlement_csv(
        HEADER
        + "OK,ELEC,1.50,egp,settled\n"
        + ",ELEC,1,EGP,SETTLED\n"
        + "BAD1,ELEC,abc,EGP,SETTLED\n"
        + "BAD2,ELEC,1,EGP,PENDING\n"
    )
    assert [r.reference_number for r in records] == ["OK"]
    assert records[0].currency == "EGP" and records[0].status == "SETTLED"
    assert len(errors) == 3
    assert "empty transaction_reference" in errors[0]
    assert "invalid amount" in errors[1]
    assert "unknown status" in errors[2]


def test_parse_errors_are_surfaced_in_report_summary():
    report = compare("X,ELEC,abc,EGP,SETTLED\n", [])
    assert len(report.report_summary["parse_errors"]) == 1


def test_parser_file_errors(tmp_path):
    with pytest.raises(SettlementFileError, match="missing columns"):
        parse_settlement_csv("a,b\n1,2\n")
    with pytest.raises(SettlementFileError, match="Cannot read"):
        parse_settlement_file(tmp_path / "nope.csv")
    bom = tmp_path / "bom.csv"
    bom.write_text(HEADER + "A,ELEC,1,EGP,SETTLED\n", encoding="utf-8-sig")
    assert len(parse_settlement_file(bom)[0]) == 1


def test_missing_settlement_file_makes_listener_failure_isolated(tmp_path):
    job = ReconciliationJob(
        SettlementComparator(FakePaymentReader([])), InMemoryReportRepository(), tmp_path, tmp_path
    )
    bus = InMemoryEventBus()
    ReconciliationListener(job).register(bus)
    bus.publish(
        Event(
            RECONCILIATION_REQUESTED,
            {"biller_id": "b", "biller_code": "ELEC", "settlement_date": "2026-12-16"},
        )
    )
    assert len(bus.failures) == 1
    assert "Cannot read settlement file" in bus.failures[0].error


def test_cli_publishes_event(monkeypatch):
    import sys
    import types

    from src.reconciliation import cli
    from tests.fakes import FakeRedis

    fake = FakeRedis()
    fake_module = types.SimpleNamespace(
        Redis=types.SimpleNamespace(from_url=lambda url, decode_responses=True: fake)
    )
    monkeypatch.setitem(sys.modules, "redis", fake_module)
    argv = ["--biller-id", "b", "--biller-code", "ELEC", "--date", "2026-12-16"]
    assert cli.main(argv) == 0
    event = Event.from_json(fake.streams["paylink.events"][0][1]["event"])
    assert event.event_type == RECONCILIATION_REQUESTED
    assert event.payload["settlement_date"] == "2026-12-16"

    fake.fail_xadd = True
    assert cli.main(argv) == 1


def test_unrecognised_settlement_status_is_a_mismatch_not_a_keyerror():
    from src.reconciliation.models import SettlementRecord

    record = SettlementRecord(1, "PL-1", "ELEC", Decimal("100.00"), "EGP", "PENDING")
    comparator = SettlementComparator(FakePaymentReader([payment("PL-1", "Completed")]))
    report = comparator.compare("b", "ELEC", DAY, [record])
    (found,) = report.discrepancies
    assert found.type is DiscrepancyType.STATUS_MISMATCH
    assert "Unrecognised settlement status 'PENDING'" in found.detail


@pytest.mark.parametrize("state", ["Completed", "Failed"])
def test_reversed_settlement_without_refunded_state_needs_manual_review(state):
    report = compare("R,ELEC,100.00,EGP,REVERSED\n", [payment("R", state)])
    (found,) = report.discrepancies
    assert found.type is DiscrepancyType.STATUS_MISMATCH
    assert found.severity is Severity.HIGH
    assert "no Refunded state" in found.detail
