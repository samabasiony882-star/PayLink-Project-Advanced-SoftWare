from decimal import Decimal, ROUND_HALF_UP


class CommissionCalculator:

    COMMISSION_RATE = Decimal("0.40")

    def calculate(
        self,
        service_fee: Decimal,
        payment_state: str,
        is_agent_terminal: bool
    ) -> Decimal:

        if service_fee < Decimal("0"):
            raise ValueError("Service fee cannot be negative")

        if payment_state != "Completed":
            return Decimal("0.00")

        if not is_agent_terminal:
            return Decimal("0.00")

        commission = service_fee * self.COMMISSION_RATE

        return commission.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )