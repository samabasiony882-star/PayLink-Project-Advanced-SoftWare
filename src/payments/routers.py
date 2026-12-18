from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from src.database import get_db
from .schemas import PaymentCreate, PaymentResponse
from .service import PaymentService, PaymentError

router = APIRouter(prefix="/api/v1/payments", tags=["Payments"])

@router.post("", response_model=PaymentResponse)
def create_payment(payload: PaymentCreate, db: Session = Depends(get_db)):
    try:
        return PaymentService(db).create_payment(payload)
    except PaymentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@router.get("/reports/daily-totals")
def daily_totals(day: date = Query(default_factory=date.today), db: Session = Depends(get_db)):
    return PaymentService(db).daily_totals(day)

@router.get("/{payment_reference}")
def get_payment(payment_reference: str, db: Session = Depends(get_db)):
    result = PaymentService(db).search_history(payment_reference)
    if result is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment, transitions, ledger, attempts = result
    return {
        "payment": PaymentResponse.model_validate(payment),
        "transitions": [{"from_state": x.from_state, "to_state": x.to_state,
                         "reason": x.reason, "transitioned_at": x.transitioned_at} for x in transitions],
        "ledger_entries": [{"id": x.id, "entry_type": x.entry_type, "amount": x.amount,
                            "reference": x.reference, "description": x.description,
                            "created_at": x.created_at} for x in ledger],
        "biller_attempts": [{"outcome": x.outcome, "request": x.request_payload,
                             "response": x.response_payload, "error": x.error_message,
                             "created_at": x.created_at} for x in attempts],
    }

@router.post("/callbacks/topupnet")
def topupnet_callback(payment_reference: str, result: str,
                      transaction_id: str | None = None, db: Session = Depends(get_db)):
    try:
        payment = PaymentService(db).process_callback(payment_reference, result, transaction_id)
        return {"accepted": True, "payment_reference": payment_reference,
                "state": payment.state if payment else None}
    except PaymentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
