from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .models import LedgerEntry

class FraudError(Exception):
    pass

class FraudCheck:
    def __init__(self, next_check=None):
        self.next_check = next_check

    def handle(self, db: Session, user, wallet, amount: Decimal):
        if self.next_check:
            return self.next_check.handle(db, user, wallet, amount)
        return True

class DailyLimitCheck(FraudCheck):
    """Unverified accounts: EGP 5,000/day. Verified accounts: EGP 30,000/day."""
    def handle(self, db, user, wallet, amount):
        limit = Decimal("30000.00") if user.is_verified else Decimal("5000.00")
        start = datetime.now(timezone.utc) - timedelta(days=1)
        used = db.scalar(
            select(func.coalesce(func.sum(LedgerEntry.amount), 0))
            .where(
                LedgerEntry.wallet_id == wallet.id,
                LedgerEntry.entry_type == "CREDIT",
                LedgerEntry.created_at >= start,
            )
        ) or Decimal("0.00")
        if Decimal(str(used)) + amount > limit:
            raise FraudError(f"Daily top-up limit exceeded. Limit: {limit} EGP")
        return super().handle(db, user, wallet, amount)

class VelocityCheck(FraudCheck):
    """Block a wallet after more than five ledger operations in one minute."""
    def handle(self, db, user, wallet, amount):
        start = datetime.now(timezone.utc) - timedelta(minutes=1)
        count = db.scalar(
            select(func.count(LedgerEntry.id)).where(
                LedgerEntry.wallet_id == wallet.id,
                LedgerEntry.created_at >= start,
            )
        ) or 0
        if count >= 5:
            raise FraudError("Velocity limit exceeded: more than 5 operations per minute.")
        return super().handle(db, user, wallet, amount)

def run_topup_checks(db, user, wallet, amount):
    chain = DailyLimitCheck(VelocityCheck())
    return chain.handle(db, user, wallet, amount)
