from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class BillerCreate(BaseModel):

    # Basic biller information
    code: str
    name: str
    service_type: str
    protocol: str

    # Required customer input fields
    required_fields: dict

    # Allowed payment range
    min_amount: Decimal = Field(gt=0)
    max_amount: Decimal = Field(gt=0)


class BillerUpdate(BaseModel):

    name: str | None = None

    required_fields: dict | None = None

    min_amount: Decimal | None = Field(
        default=None,
        gt=0
    )

    max_amount: Decimal | None = Field(
        default=None,
        gt=0
    )


class BillerResponse(BaseModel):

    # Read data directly from SQLAlchemy models
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    service_type: str
    protocol: str
    required_fields: dict
    min_amount: Decimal
    max_amount: Decimal
    is_active: bool