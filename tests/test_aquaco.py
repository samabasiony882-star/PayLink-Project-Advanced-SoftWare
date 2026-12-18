import asyncio
import httpx
import pytest

from src.integrations.aquaco import AquaCoAdapter
from decimal import Decimal


def run_async(coro):
    return asyncio.run(coro)



def mock_async_client(monkeypatch, handler):
    transport = httpx.MockTransport(handler)

    original_async_client = httpx.AsyncClient

    monkeypatch.setattr(
        "src.integrations.aquaco.httpx.AsyncClient",
        lambda: original_async_client(transport=transport)
    )


def test_successful_inquiry(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            text="""
            <InquiryResponse>
                <Status>SUCCESS</Status>
                <Reference>REF123</Reference>
                <Amount>250.00</Amount>
            </InquiryResponse>
            """
        )

    mock_async_client(monkeypatch, handler)

    adapter = AquaCoAdapter("https://mock-aquaco.com")

    request = {
        "customer_data": {
            "account_number": "123456"
        }
    }

    result = run_async(adapter.inquire(request))

    assert result == {
        "status": "SUCCESS",
        "bill_reference": "REF123",
        "bill_amount": "250.00"
    }


def test_inquiry_sends_correct_xml(monkeypatch):
    def handler(request):
        body = request.content.decode()

        assert "<AccountNumber>123456</AccountNumber>" in body
        assert request.headers["Content-Type"] == "application/xml"

        return httpx.Response(
            200,
            text="""
            <InquiryResponse>
                <Status>SUCCESS</Status>
                <Reference>REF123</Reference>
                <Amount>250.00</Amount>
            </InquiryResponse>
            """
        )

    mock_async_client(monkeypatch, handler)

    adapter = AquaCoAdapter("https://mock-aquaco.com")

    request = {
        "customer_data": {
            "account_number": "123456"
        }
    }

    result = run_async(adapter.inquire(request))

    assert result["status"] == "SUCCESS"


def test_successful_payment(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            text="""
            <PaymentResponse>
                <Status>SUCCESS</Status>
                <TransactionId>TXN789</TransactionId>
                <Message>Payment completed</Message>
            </PaymentResponse>
            """
        )

    mock_async_client(monkeypatch, handler)

    adapter = AquaCoAdapter("https://mock-aquaco.com")

    request = {
        "customer_data": {
            "account_number": "123456"
        },
        "bill_reference": "REF123",
        "amount": Decimal("250.00"),
        "payment_reference": "PAY001"
    }

    result = run_async(adapter.pay(request))

    assert result == {
        "status": "SUCCESS",
        "biller_transaction_id": "TXN789",
        "message": "Payment completed",
        "error_code": None
    }


def test_payment_sends_correct_xml(monkeypatch):
    def handler(request):
        body = request.content.decode()

        assert "<AccountNumber>123456</AccountNumber>" in body
        assert "<Reference>REF123</Reference>" in body
        assert "<PaymentAmount>250.00</PaymentAmount>" in body
        assert "<ClientReference>PAY001</ClientReference>" in body

        return httpx.Response(
            200,
            text="""
            <PaymentResponse>
                <Status>SUCCESS</Status>
                <TransactionId>TXN789</TransactionId>
                <Message>Payment completed</Message>
            </PaymentResponse>
            """
        )

    mock_async_client(monkeypatch, handler)

    adapter = AquaCoAdapter("https://mock-aquaco.com")

    request = {
        "customer_data": {
            "account_number": "123456"
        },
        "bill_reference": "REF123",
        "amount": Decimal("250.00"),
        "payment_reference": "PAY001"
    }

    result = run_async(adapter.pay(request))

    assert result["status"] == "SUCCESS"


def test_payment_http_error(monkeypatch):
    def handler(request):
        return httpx.Response(500, text="Server Error")

    mock_async_client(monkeypatch, handler)

    adapter = AquaCoAdapter("https://mock-aquaco.com")

    request = {
        "customer_data": {
            "account_number": "123456"
        },
        "bill_reference": "REF123",
        "amount": Decimal("250.00"),
        "payment_reference": "PAY001"
    }

    with pytest.raises(httpx.HTTPStatusError):
        run_async(adapter.pay(request))


def test_payment_timeout(monkeypatch):
    def handler(request):
        raise httpx.TimeoutException("Request timed out")

    mock_async_client(monkeypatch, handler)

    adapter = AquaCoAdapter("https://mock-aquaco.com")

    request = {
        "customer_data": {
            "account_number": "123456"
        },
        "bill_reference": "REF123",
        "amount": Decimal("250.00"),
        "payment_reference": "PAY001"
    }

    with pytest.raises(httpx.TimeoutException):
        run_async(adapter.pay(request))


def test_payment_invalid_xml(monkeypatch):
    def handler(request):
        return httpx.Response(
            200,
            text="<PaymentResponse><Status>SUCCESS"
        )

    mock_async_client(monkeypatch, handler)

    adapter = AquaCoAdapter("https://mock-aquaco.com")

    request = {
        "customer_data": {
            "account_number": "123456"
        },
        "bill_reference": "REF123",
        "amount": Decimal("250.00"),
        "payment_reference": "PAY001"
    }

    with pytest.raises(Exception):
        run_async(adapter.pay(request))