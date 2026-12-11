from fastapi import FastAPI
from src.wallet.routers import router as wallet_router

app = FastAPI(title="PayLink API", version="0.1.0")

app.include_router(wallet_router)


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "paylink-backend"}