from fastapi import FastAPI, BackgroundTasks
import httpx
import asyncio

app = FastAPI(title="TopUpNet Mock Server")


async def send_callback(callback_url: str, payment_reference: str):

    # Simulate the delay before receiving the final result
    await asyncio.sleep(5)

    callback_data = {
        "payment_reference": payment_reference,
        "transaction_id": "TN-TXN-001",
        "status": "success"
    }

    async with httpx.AsyncClient() as client:

        await client.post(
            callback_url,
            json=callback_data,
            timeout=10
        )


@app.post("/topup")
async def topup(data: dict, background_tasks: BackgroundTasks):

    # Process the request asynchronously
    background_tasks.add_task(
        send_callback,
        data["callback_url"],
        data["payment_reference"]
    )

    return {
        "status": "accepted",
        "transaction_id": "TN-TXN-001"
    }