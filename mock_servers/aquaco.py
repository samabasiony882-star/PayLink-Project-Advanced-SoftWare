from fastapi import FastAPI, Request
import xml.etree.ElementTree as ET

app = FastAPI(title="AquaCo Mock Server")


BILLS = {
    "ACC123": {
        "amount": "200.00",
        "reference": "AQ-BILL-001"
    }
}


@app.post("/inquire")
async def inquire(request: Request):

    # Read XML request
    body = await request.body()

    root = ET.fromstring(body)

    account_number = root.findtext("AccountNumber")

    bill = BILLS.get(account_number)

    response = ET.Element("InquiryResponse")

    if not bill:

        ET.SubElement(response, "Status").text = "FAILED"
        ET.SubElement(response, "Message").text = "Account not found."

    else:

        ET.SubElement(response, "Status").text = "SUCCESS"
        ET.SubElement(response, "Reference").text = bill["reference"]
        ET.SubElement(response, "Amount").text = bill["amount"]

    return ET.tostring(response, encoding="unicode")


@app.post("/pay")
async def pay(request: Request):

    body = await request.body()

    root = ET.fromstring(body)

    account_number = root.findtext("AccountNumber")

    amount = root.findtext("PaymentAmount")

    bill = BILLS.get(account_number)

    response = ET.Element("PaymentResponse")

    if not bill:

        ET.SubElement(response, "Status").text = "FAILED"
        ET.SubElement(response, "ErrorCode").text = "ACCOUNT_NOT_FOUND"
        ET.SubElement(response, "Message").text = "Account not found."

    elif float(amount) > float(bill["amount"]):

        # Reject payments above the bill amount
        ET.SubElement(response, "Status").text = "FAILED"
        ET.SubElement(response, "ErrorCode").text = "AMOUNT_EXCEEDED"
        ET.SubElement(response, "Message").text = "Payment exceeds bill amount."

    else:

        ET.SubElement(response, "Status").text = "SUCCESS"
        ET.SubElement(response, "TransactionId").text = "AQ-TXN-001"
        ET.SubElement(response, "Message").text = "Payment completed."

    return ET.tostring(response, encoding="unicode")