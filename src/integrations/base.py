from abc import ABC, abstractmethod

from .contracts import InquiryRequest, PaymentRequest, BillerResponse


class BillerAdapter(ABC):

    # Used by billers that support bill inquiry
    async def inquire(self, request: InquiryRequest) -> dict:

        raise NotImplementedError(
            "This biller does not support inquiry."
        )

    # Every adapter must implement payment
    @abstractmethod
    async def pay(self, request: PaymentRequest) -> BillerResponse:

        pass