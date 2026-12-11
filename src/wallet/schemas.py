from decimal import Decimal
from pydantic import BaseModel, ConfigDict, EmailStr, Field

class UserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str
    is_verified: bool
    is_frozen: bool

class WalletOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    balance: Decimal
    currency: str
    is_frozen: bool

class AmountRequest(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    reference: str = Field(min_length=3, max_length=100)

class HoldRequest(AmountRequest):
    reason: str = Field(default="", max_length=255)

class Message(BaseModel):
    message: str
