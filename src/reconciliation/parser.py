"""Settlement file parser.

ASSUMPTION (settlement file format): UTF-8 CSV with a header row and columns

    transaction_reference,biller_code,amount,currency,status

``status`` is one of SETTLED, REJECTED, REVERSED (case-insensitive). ``amount`` is
the amount the biller received (PayLink's ``bill_amount``, i.e. excluding PayLink's
service fee). Change ``REQUIRED_COLUMNS`` / ``parse_settlement_csv`` if the real
biller file differs. Malformed rows never abort the run; they are returned as
``errors`` and surfaced in the report summary.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import List, Tuple, Union

from src.reconciliation.models import SettlementRecord

REQUIRED_COLUMNS = ("transaction_reference", "biller_code", "amount", "currency", "status")
VALID_STATUSES = {"SETTLED", "REJECTED", "REVERSED"}


class SettlementFileError(Exception):
    """The file is unreadable or its header is wrong (nothing can be parsed)."""


def parse_settlement_csv(text: str) -> Tuple[List[SettlementRecord], List[str]]:
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise SettlementFileError(f"Settlement file is missing columns: {', '.join(missing)}")
    reader.fieldnames = header

    records: List[SettlementRecord] = []
    errors: List[str] = []
    for row in reader:
        line = reader.line_num
        try:
            reference = (row["transaction_reference"] or "").strip()
            if not reference:
                raise ValueError("empty transaction_reference")
            status = (row["status"] or "").strip().upper()
            if status not in VALID_STATUSES:
                raise ValueError(f"unknown status '{row['status']}'")
            try:
                amount = Decimal((row["amount"] or "").strip())
            except InvalidOperation as exc:
                raise ValueError(f"invalid amount '{row['amount']}'") from exc
            records.append(
                SettlementRecord(
                    line_number=line,
                    reference_number=reference,
                    biller_code=(row["biller_code"] or "").strip(),
                    amount=amount,
                    currency=(row["currency"] or "").strip().upper(),
                    status=status,
                )
            )
        except ValueError as exc:
            errors.append(f"line {line}: {exc}")
    return records, errors


def parse_settlement_file(path: Union[str, Path]) -> Tuple[List[SettlementRecord], List[str]]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SettlementFileError(f"Cannot read settlement file {path}: {exc}") from exc
    return parse_settlement_csv(text)
