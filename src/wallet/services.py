from decimal import Decimal
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import User, Wallet, LedgerEntry, WalletHold, AuditLog
from .fraud import run_topup_checks, FraudError

class BusinessError(Exception):
    pass

def audit(db, user_id, action, entity_type, entity_id, details=""):
    db.add(AuditLog(
        user_id=user_id, action=action, entity_type=entity_type,
        entity_id=str(entity_id), details=details
    ))

def register_user(db: Session, full_name: str, email: str):
    if db.scalar(select(User).where(User.email == email)):
        raise BusinessError("Email is already registered.")
    user = User(full_name=full_name, email=email)
    db.add(user)
    db.flush()
    wallet = Wallet(user_id=user.id, balance=Decimal("0.00"))
    db.add(wallet)
    audit(db, user.id, "USER_REGISTERED", "User", user.id, email)
    db.commit()
    db.refresh(user)
    return user

def verify_user(db: Session, user_id: int):
    user = db.get(User, user_id)
    if not user:
        raise BusinessError("User not found.")
    user.is_verified = True
    audit(db, user.id, "USER_VERIFIED", "User", user.id)
    db.commit()
    db.refresh(user)
    return user

def set_frozen(db: Session, user_id: int, frozen: bool):
    user = db.get(User, user_id)
    if not user:
        raise BusinessError("User not found.")
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id).with_for_update())
    user.is_frozen = frozen
    wallet.is_frozen = frozen
    audit(db, user.id, "WALLET_FROZEN" if frozen else "WALLET_UNFROZEN",
          "Wallet", wallet.id)
    db.commit()
    db.refresh(wallet)
    return wallet

def top_up(db: Session, user_id: int, amount: Decimal, reference: str):
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id).with_for_update())
    user = db.get(User, user_id)
    if not wallet or not user:
        raise BusinessError("User or wallet not found.")
    if user.is_frozen or wallet.is_frozen:
        raise BusinessError("Wallet is frozen.")
    if db.scalar(select(LedgerEntry).where(LedgerEntry.reference == reference)):
        raise BusinessError("Duplicate transaction reference.")
    run_topup_checks(db, user, wallet, amount)
    wallet.balance += amount
    db.add(LedgerEntry(wallet_id=wallet.id, entry_type="CREDIT", amount=amount,
                       reference=reference, description="Wallet top-up"))
    audit(db, user.id, "WALLET_TOP_UP", "Wallet", wallet.id, f"{amount} EGP")
    db.commit()
    db.refresh(wallet)
    return wallet

def create_hold(db: Session, user_id: int, amount: Decimal, reference: str, reason: str):
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == user_id).with_for_update())
    user = db.get(User, user_id)
    if not wallet or not user:
        raise BusinessError("User or wallet not found.")
    if user.is_frozen or wallet.is_frozen:
        raise BusinessError("Wallet is frozen.")
    if db.scalar(select(WalletHold).where(WalletHold.reference == reference)):
        raise BusinessError("Duplicate hold reference.")
    active_holds = db.scalar(
        select(WalletHold.amount).where(
            WalletHold.wallet_id == wallet.id, WalletHold.status == "ACTIVE"
        )
    )
    # Sum all active holds; available balance = balance - active holds.
    from sqlalchemy import func
    held = db.scalar(select(func.coalesce(func.sum(WalletHold.amount), 0)).where(
        WalletHold.wallet_id == wallet.id, WalletHold.status == "ACTIVE"
    )) or Decimal("0.00")
    if wallet.balance - Decimal(str(held)) < amount:
        raise BusinessError("Insufficient available balance.")
    hold = WalletHold(wallet_id=wallet.id, amount=amount, reference=reference, reason=reason)
    db.add(hold)
    audit(db, user.id, "HOLD_CREATED", "WalletHold", reference, f"{amount} EGP")
    db.commit()
    db.refresh(hold)
    return hold

def finish_hold(db: Session, hold_id: int, capture: bool):
    hold = db.scalar(select(WalletHold).where(WalletHold.id == hold_id).with_for_update())
    if not hold:
        raise BusinessError("Hold not found.")
    if hold.status != "ACTIVE":
        raise BusinessError("Hold is not active.")
    wallet = db.scalar(select(Wallet).where(Wallet.id == hold.wallet_id).with_for_update())
    user = db.get(User, wallet.user_id)
    if capture:
        if wallet.balance < hold.amount:
            raise BusinessError("Wallet balance is insufficient.")
        wallet.balance -= hold.amount
        db.add(LedgerEntry(wallet_id=wallet.id, entry_type="DEBIT", amount=hold.amount,
                           reference=f"HOLD-CAPTURE-{uuid4().hex}",
                           description=f"Captured hold {hold.id}"))
        hold.status = "CAPTURED"
        action = "HOLD_CAPTURED"
    else:
        hold.status = "RELEASED"
        action = "HOLD_RELEASED"
    audit(db, user.id, action, "WalletHold", hold.id, f"{hold.amount} EGP")
    db.commit()
    db.refresh(hold)
    return hold
