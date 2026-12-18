import httpx
import xml.etree.ElementTree as ET

from .base import BillerAdapter
from .contracts import InquiryRequest, PaymentRequest


class AquaCoAdapter(BillerAdapter):

    def __init__(self, base_url: str):

        self.base_url = base_url

    def create_xml(self, root_name: str, fields: dict):

        # Build an XML request from dictionary fields
        root = ET.Element(root_name)

        for key, value in fields.items():

            ET.SubElement(root, key).text = str(value)

        return ET.tostring(
            root,
            encoding="unicode"
        )

    def parse_xml(self, xml_response: str):

        # Convert XML response into a dictionary
        root = ET.fromstring(xml_response)

        return {
            child.tag: child.text
            for child in root
        }

    async def inquire(self, request: InquiryRequest):

        payload = {
            "AccountNumber": request["customer_data"]["account_number"]
        }

        xml_data = self.create_xml(
            "InquiryRequest",
            payload
        )

        async with httpx.AsyncClient() as client:

            response = await client.post(
                f"{self.base_url}/inquire",
                content=xml_data,
                headers={"Content-Type": "application/xml"},
                timeout=10
            )

            response.raise_for_status()

            result = self.parse_xml(response.text)

            return {
                "status": result["Status"],
                "bill_reference": result["Reference"],
                "bill_amount": result["Amount"]
            }

    async def pay(self, request: PaymentRequest):

        payload = {
            "AccountNumber": request["customer_data"]["account_number"],
            "Reference": request["bill_reference"],
            "PaymentAmount": request["amount"],
            "ClientReference": request["payment_reference"]
        }

        xml_data = self.create_xml(
            "PaymentRequest",
            payload
        )

        async with httpx.AsyncClient() as client:

            response = await client.post(
                f"{self.base_url}/pay",
                content=xml_data,
                headers={"Content-Type": "application/xml"},
                timeout=10
            )

            response.raise_for_status()

            result = self.parse_xml(response.text)

            # Normalize AquaCo's response
            return {
                "status": result["Status"],
                "biller_transaction_id": result.get("TransactionId"),
                "message": result.get("Message", ""),
                "error_code": result.get("ErrorCode")
            }