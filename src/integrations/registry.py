from .electroco import ElectroCoAdapter
from .aquaco import AquaCoAdapter
from .topupnet import TopUpNetAdapter


# Maps biller codes to their adapter classes
ADAPTER_REGISTRY = {
    "ELECTROCO": ElectroCoAdapter,
    "AQUACO": AquaCoAdapter,
    "TOPUPNET": TopUpNetAdapter
}