from decimal import Decimal

from sqlalchemy import String, Boolean, Numeric, JSON
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class Biller(Base):

    __tablename__ = "billers"

    # Unique identifier for each biller
    id: Mapped[int] = mapped_column(
        primary_key=True
    )

    # Unique biller code used by the system
    code: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        nullable=False
    )

    # Display name of the biller
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    # Type of service provided
    service_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    # Communication protocol used by the biller
    protocol: Mapped[str] = mapped_column(
        String(30),
        nullable=False
    )

    # Customer fields required by this biller
    required_fields: Mapped[dict] = mapped_column(
        JSON,
        nullable=False
    )

    # Minimum allowed payment amount
    min_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2),
        nullable=False
    )

    # Maximum allowed payment amount
    max_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2),
        nullable=False
    )

    # Controls whether customers can use this biller
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False
    )