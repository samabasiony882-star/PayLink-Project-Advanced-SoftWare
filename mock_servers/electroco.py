from fastapi import FastAPI

app = FastAPI(title="ElectroCo Mock Server")


# Simulated electricity bills
BILLS = {
    "123456789": {
        "amount": "350.00",
        "reference": "EC-BILL-001"
    }
}


@app.post("/inquire")
def inquire(data: dict):

    meter_number = data.get("meter_number")

    bill = BILLS.get(meter_number)

    if not bill:

        return {
            "status": "FAILED",
            "message": "Meter not found."
        }

    return {
        "status": "SUCCESS",
        "bill_amount": bill["amount"],
        "bill_reference": bill["reference"]
    }


@app.post("/pay")
def pay(data: dict):

    meter_number = data.get("meter_number")

    if meter_number not in BILLS:

        return {
            "status": "FAILED",
            "message": "Invalid meter number."
        }

    return {
        "status": "SUCCESS",
        "transaction_id": "EC-TXN-001",
        "message": "Electricity bill paid successfully."
    }