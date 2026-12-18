from fastapi import FastAPI
from src.wallet.routers import router as wallet_router
from src.payments.routers import router as payment_router
from src.billers.routers import router as biller_router

app = FastAPI(title="PayLink API", version="0.1.0")

app.include_router(wallet_router)
app.include_router(payment_router)

app.include_router(biller_router)

@app.get("/health")
def health_check():
    return {"status": "ok", "service": "paylink-backend"}