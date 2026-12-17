import asyncio
import httpx

import pytest

from decimal import Decimal

from src.integrations.electroco import ElectroCoAdapter


# Shared payment request for testing
def create_payment_request():

    return {
        "customer_data": {
            "meter_number": "123456789"
        },
        "bill_reference": "EC-BILL-001",
        "amount": Decimal("350.00"),
        "payment_reference": "PAY-1001"
    }


def run_async(coroutine):
    return asyncio.run(coroutine)


def patch_http_client(monkeypatch, handler):

    # Save the original HTTP client
    original_client = httpx.AsyncClient

    # Create a client using the mock transport
    def mock_client(*args, **kwargs):

        kwargs["transport"] = httpx.MockTransport(handler)

        return original_client(*args, **kwargs)

    monkeypatch.setattr(
        "src.integrations.electroco.httpx.AsyncClient",
        mock_client
    )


def test_electroco_successful_inquiry(monkeypatch):

    # Arrange
    def handler(request):

        return httpx.Response(
            200,
            json={
                "status": "SUCCESS",
                "bill_reference": "EC-BILL-001",
                "bill_amount": "350.00"
            }
        )

    patch_http_client(monkeypatch, handler)

    adapter = ElectroCoAdapter("http://electroco")

    inquiry_request = {
        "customer_data": {
            "meter_number": "123456789"
        }
    }

    # Act
    result = run_async(
        adapter.inquire(inquiry_request)
    )

    # Assert
    assert result["status"] == "SUCCESS"
    assert result["bill_amount"] == "350.00"


def test_electroco_successful_payment(monkeypatch):

    # Arrange
    def handler(request):

        return httpx.Response(
            200,
            json={
                "status": "SUCCESS",
                "transaction_id": "EC-TXN-001",
                "message": "Payment completed"
            }
        )

    patch_http_client(monkeypatch, handler)

    adapter = ElectroCoAdapter("http://electroco")

    payment_request = create_payment_request()

    # Act
    result = run_async(
        adapter.pay(payment_request)
    )

    # Assert
    assert result["status"] == "SUCCESS"
    assert result["biller_transaction_id"] == "EC-TXN-001"


def test_electroco_sends_correct_payment_data(monkeypatch):

    # Arrange
    def handler(request):

        import json

        payload = json.loads(request.content)

        assert payload["meter_number"] == "123456789"
        assert payload["amount"] == "350.00"
        assert payload["payment_reference"] == "PAY-1001"

        return httpx.Response(
            200,
            json={
                "status": "SUCCESS",
                "transaction_id": "EC-TXN-001"
            }
        )

    patch_http_client(monkeypatch, handler)

    adapter = ElectroCoAdapter("http://electroco")

    # Act
    result = run_async(
        adapter.pay(create_payment_request())
    )

    # Assert
    assert result["status"] == "SUCCESS"


def test_electroco_http_error(monkeypatch):

    # Arrange
    def handler(request):

        return httpx.Response(500)

    patch_http_client(monkeypatch, handler)

    adapter = ElectroCoAdapter("http://electroco")

    # Act & Assert
    with pytest.raises(httpx.HTTPStatusError):

        run_async(
            adapter.pay(create_payment_request())
        )


def test_electroco_timeout(monkeypatch):

    # Arrange
    def handler(request):

        raise httpx.TimeoutException("Request timed out")

    patch_http_client(monkeypatch, handler)

    adapter = ElectroCoAdapter("http://electroco")

    # Act & Assert
    with pytest.raises(httpx.TimeoutException):

        run_async(
            adapter.pay(create_payment_request())
        )


def test_electroco_invalid_response(monkeypatch):

    # Arrange
    def handler(request):

        return httpx.Response(
            200,
            json={
                "transaction_id": "EC-TXN-001"
            }
        )

    patch_http_client(monkeypatch, handler)

    adapter = ElectroCoAdapter("http://electroco")

    # Act & Assert
    with pytest.raises(KeyError):

        run_async(
            adapter.pay(create_payment_request())
        )