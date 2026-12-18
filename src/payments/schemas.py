from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


# Payment states
class PaymentStatus(str, Enum):
    INITIATED = "Initiated"
    FUNDS_HELD = "FundsHeld"
    SENT_TO_BILLER = "SentToBiller"
    COMPLETED = "Completed"
    REJECTED = "Rejected"
    FAILED = "Failed"
    UNKNOWN = "Unknown"
    REFUNDED = "Refunded"


# Request sent by the customer to create a payment
class PaymentCreate(BaseModel):
    customer_id: int = Field(gt=0)

    agent_id: int | None = Field(default=None, gt=0)

    biller_code: str = Field(min_length=1, max_length=50)

    service_category: str = Field(min_length=1, max_length=50)

    customer_data: dict

    bill_reference: str = Field(min_length=1, max_length=100)

    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)

    idempotency_key: str = Field(min_length=1, max_length=100)

    payment_channel: str = Field(default="WALLET", pattern="^(WALLET|AGENT_TERMINAL)$")


# Response returned after creating a payment
class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    payment_reference: str
    customer_id: int
    biller_code: str
    amount: Decimal
    fee: Decimal
    total_amount: Decimal
    state: PaymentStatus


# Inquiry request agreed with Member 3
class InquiryRequest(BaseModel):
    customer_data: dict


# Payment request sent to a Biller Adapter
class BillerPaymentRequest(BaseModel):
    customer_data: dict

    bill_reference: str

    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)

    payment_reference: str


# Unified response agreed with Member 3
class UnifiedPaymentResponse(BaseModel):
    status: str = Field(pattern="^(SUCCESS|FAILED|PENDING)$")

    biller_transaction_id: str | None = None

    message: str

    error_code: str | None = None

class PaymentHistoryResponse(BaseModel):
    payment: PaymentResponse
    transitions: list[dict]
    ledger_entries: list[dict]
    biller_attempts: list[dict]