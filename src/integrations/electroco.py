import httpx

from .base import BillerAdapter
from .contracts import InquiryRequest, PaymentRequest


class ElectroCoAdapter(BillerAdapter):

    def __init__(self, base_url: str):

        self.base_url = base_url

    async def inquire(self, request: InquiryRequest):

        # Get customer meter number
        payload = {
            "meter_number": request["customer_data"]["meter_number"]
        }

        async with httpx.AsyncClient() as client:

            response = await client.post(
                f"{self.base_url}/inquire",
                json=payload,
                timeout=10
            )

            response.raise_for_status()

            return response.json()

    async def pay(self, request: PaymentRequest):

        # Prepare the payment request
        payload = {
            "meter_number": request["customer_data"]["meter_number"],
            "bill_reference": request["bill_reference"],
            "amount": str(request["amount"]),
            "payment_reference": request["payment_reference"]
        }

        async with httpx.AsyncClient() as client:

            response = await client.post(
                f"{self.base_url}/pay",
                json=payload,
                timeout=10
            )

            response.raise_for_status()

            result = response.json()

            # Convert the biller's response to a unified format
            return {
                "status": result["status"],
                "biller_transaction_id": result.get("transaction_id"),
                "message": result.get("message", ""),
                "error_code": result.get("error_code")
            }