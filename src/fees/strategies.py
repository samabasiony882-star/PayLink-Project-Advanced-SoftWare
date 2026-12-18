from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from .promotions import Promotion


class FeeStrategy(ABC):

    @abstractmethod
    def calculate(self, amount: Decimal) -> Decimal:
        pass


class FixedFeeStrategy(FeeStrategy):

    def calculate(self, amount: Decimal) -> Decimal:
        return Decimal("2.50")


class MobileFeeStrategy(FeeStrategy):

    def calculate(self, amount: Decimal) -> Decimal:
        percentage_fee = amount * Decimal("0.015")

        fee = max(percentage_fee, Decimal("1.00"))

        return fee.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )


class InternetFeeStrategy(FeeStrategy):

    def calculate(self, amount: Decimal) -> Decimal:

        if amount <= Decimal("200"):
            return Decimal("2.00")

        return Decimal("4.00")


class FeeCalculator:

    def __init__(self):

        self.strategies = {
            "Electricity": FixedFeeStrategy(),
            "Water": FixedFeeStrategy(),
            "Mobile": MobileFeeStrategy(),
            "Mobile Top-up": MobileFeeStrategy(),
            "Internet": InternetFeeStrategy(),
        }

    def calculate_fee(
        self,
        service_category: str,
        amount: Decimal,
        promotion: Promotion | None = None,
        current_time: datetime | None = None
    ) -> Decimal:

        if amount <= Decimal("0"):
            raise ValueError("Amount must be greater than zero")

        if promotion is not None:

            if current_time is None:
                current_time = datetime.now(
                    promotion.start_date.tzinfo
                )

            if promotion.is_active(current_time):
                return Decimal("0.00")

        strategy = self.strategies.get(service_category)

        if strategy is None:
            raise ValueError("Unsupported service category")

        return strategy.calculate(amount)