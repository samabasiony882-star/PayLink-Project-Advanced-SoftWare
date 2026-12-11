from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..database import get_db
from . import schemas, services
from .services import BusinessError
from .fraud import FraudError
from .models import Wallet, WalletHold

router = APIRouter(prefix="/api/v1", tags=["Accounts & Wallet"])

def run_service(fn, *args):
    try:
        return fn(*args)
    except (BusinessError, FraudError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.post("/users", response_model=schemas.UserOut, status_code=201)
def create_user(data: schemas.UserCreate, db: Session = Depends(get_db)):
    return run_service(services.register_user, db, data.full_name, str(data.email))

@router.post("/users/{user_id}/verify", response_model=schemas.UserOut)
def verify_user(user_id: int, db: Session = Depends(get_db)):
    return run_service(services.verify_user, db, user_id)

@router.post("/users/{user_id}/freeze", response_model=schemas.WalletOut)
def freeze_wallet(user_id: int, db: Session = Depends(get_db)):
    return run_service(services.set_frozen, db, user_id, True)

@router.post("/users/{user_id}/unfreeze", response_model=schemas.WalletOut)
def unfreeze_wallet(user_id: int, db: Session = Depends(get_db)):
    return run_service(services.set_frozen, db, user_id, False)

@router.get("/users/{user_id}/wallet", response_model=schemas.WalletOut)
def get_wallet(user_id: int, db: Session = Depends(get_db)):
    wallet = db.query(Wallet).filter(Wallet.user_id == user_id).first()
    if not wallet:
        raise HTTPException(status_code=404, detail="Wallet not found.")
    return wallet

@router.post("/users/{user_id}/top-ups", response_model=schemas.WalletOut)
def top_up(user_id: int, data: schemas.AmountRequest, db: Session = Depends(get_db)):
    return run_service(services.top_up, db, user_id, data.amount, data.reference)

@router.post("/users/{user_id}/holds", status_code=201)
def hold(user_id: int, data: schemas.HoldRequest, db: Session = Depends(get_db)):
    return run_service(services.create_hold, db, user_id, data.amount, data.reference, data.reason)

@router.post("/holds/{hold_id}/capture")
def capture_hold(hold_id: int, db: Session = Depends(get_db)):
    return run_service(services.finish_hold, db, hold_id, True)

@router.post("/holds/{hold_id}/release")
def release_hold(hold_id: int, db: Session = Depends(get_db)):
    return run_service(services.finish_hold, db, hold_id, False)
