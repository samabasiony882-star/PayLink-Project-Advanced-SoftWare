
import asyncio
import httpx
import pytest

from decimal import Decimal
from src.integrations.topupnet import TopUpNetAdapter


def run_async(coro):
    return asyncio.run(coro)


def mock_async_client(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    original_async_client = httpx.AsyncClient

    monkeypatch.setattr(
        "src.integrations.topupnet.httpx.AsyncClient",
        lambda: original_async_client(transport=transport)
    )


def create_payment_request():
    return {
        "customer_data": {
            "phone_number": "01012345678"
        },
        "bill_reference": "TOPUP123",
        "amount": Decimal("100.00"),
        "payment_reference": "PAY001"
    }


def test_successful_topup_returns_pending(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "transaction_id": "TXN123"
            }
        )

    mock_async_client(monkeypatch, handler)

    adapter = TopUpNetAdapter(
        "https://mock-topupnet.com",
        "https://paylink.com/callback"
    )

    result = run_async(adapter.pay(create_payment_request()))

    assert result == {
        "status": "PENDING",
        "biller_transaction_id": "TXN123",
        "message": "Top-up request accepted.",
        "error_code": None
    }


def test_topup_sends_correct_payload(monkeypatch):
    def handler(request):
        payload = request.read().decode()

        import json
        data = json.loads(payload)

        assert data["phone_number"] == "01012345678"
        assert data["amount"] == "100.00"
        assert data["payment_reference"] == "PAY001"
        assert data["callback_url"] == "https://paylink.com/callback"

        return httpx.Response(
            200,
            json={"transaction_id": "TXN123"}
        )

    mock_async_client(monkeypatch, handler)

    adapter = TopUpNetAdapter(
        "https://mock-topupnet.com",
        "https://paylink.com/callback"
    )

    result = run_async(adapter.pay(create_payment_request()))

    assert result["status"] == "PENDING"


def test_topup_http_error(monkeypatch):
    def handler(request):
        return httpx.Response(500, text="Server Error")

    mock_async_client(monkeypatch, handler)

    adapter = TopUpNetAdapter(
        "https://mock-topupnet.com",
        "https://paylink.com/callback"
    )

    with pytest.raises(httpx.HTTPStatusError):
        run_async(adapter.pay(create_payment_request()))


def test_topup_timeout(monkeypatch):
    def handler(request):
        raise httpx.TimeoutException("Request timed out")

    mock_async_client(monkeypatch, handler)

    adapter = TopUpNetAdapter(
        "https://mock-topupnet.com",
        "https://paylink.com/callback"
    )

    with pytest.raises(httpx.TimeoutException):
        run_async(adapter.pay(create_payment_request()))


def test_topup_without_transaction_id(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            json={}
        )

    mock_async_client(monkeypatch, handler)

    adapter = TopUpNetAdapter(
        "https://mock-topupnet.com",
        "https://paylink.com/callback"
    )

    result = run_async(adapter.pay(create_payment_request()))

    assert result["status"] == "PENDING"
    assert result["biller_transaction_id"] is None
