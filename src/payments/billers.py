"""Adapter contract shared with the Biller Integration member.

Adapters return UnifiedPaymentResponse. Real HTTP/SOAP clients are supplied by
Member 3 and registered with register_biller; this module deliberately does
not fake external biller success.
"""
from abc import ABC, abstractmethod
from .schemas import InquiryRequest, BillerPaymentRequest, UnifiedPaymentResponse

class BillerAdapter(ABC):
    @abstractmethod
    async def inquire(self, request: InquiryRequest) -> dict:
        raise NotImplementedError

    @abstractmethod
    async def pay(self, request: BillerPaymentRequest) -> UnifiedPaymentResponse:
        raise NotImplementedError

_REGISTRY: dict[str, BillerAdapter] = {}

def register_biller(code: str, adapter: BillerAdapter) -> None:
    if not code or not isinstance(adapter, BillerAdapter):
        raise ValueError("A biller code and BillerAdapter instance are required")
    _REGISTRY[code.upper()] = adapter

def get_biller(code: str) -> BillerAdapter:
    try:
        return _REGISTRY[code.upper()]
    except KeyError as exc:
        raise LookupError(f"No biller adapter registered for {code}") from exc
