import httpx

from .base import BillerAdapter
from .contracts import PaymentRequest


class TopUpNetAdapter(BillerAdapter):

    def __init__(self, base_url: str, callback_url: str):

        self.base_url = base_url
        self.callback_url = callback_url

    async def pay(self, request: PaymentRequest):

        # Prepare the top-up request
        payload = {
            "phone_number": request["customer_data"]["phone_number"],
            "amount": str(request["amount"]),
            "payment_reference": request["payment_reference"],
            "callback_url": self.callback_url
        }

        async with httpx.AsyncClient() as client:

            response = await client.post(
                f"{self.base_url}/topup",
                json=payload,
                timeout=10
            )

            response.raise_for_status()

            result = response.json()

            # The biller accepted the request, but payment is not confirmed yet
            return {
                "status": "PENDING",
                "biller_transaction_id": result.get("transaction_id"),
                "message": "Top-up request accepted.",
                "error_code": None
            }