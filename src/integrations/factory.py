import os

from .registry import ADAPTER_REGISTRY


class BillerFactory:

    @staticmethod
    def get_adapter(biller_code: str):

        # Find the adapter class
        adapter_class = ADAPTER_REGISTRY.get(biller_code)

        if adapter_class is None:
            raise ValueError(
                f"Unsupported biller: {biller_code}"
            )

        # Read biller configuration from environment variables
        if biller_code == "ELECTROCO":

            return adapter_class(
                os.getenv("ELECTROCO_URL")
            )

        if biller_code == "AQUACO":

            return adapter_class(
                os.getenv("AQUACO_URL")
            )

        if biller_code == "TOPUPNET":

            return adapter_class(
                os.getenv("TOPUPNET_URL"),
                os.getenv("TOPUPNET_CALLBACK_URL")
            )

        raise ValueError("Missing adapter configuration.")