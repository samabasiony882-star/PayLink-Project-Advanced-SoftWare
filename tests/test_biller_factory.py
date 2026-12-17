import pytest

from src.integrations.factory import BillerFactory

from src.integrations.electroco import ElectroCoAdapter
from src.integrations.aquaco import AquaCoAdapter
from src.integrations.topupnet import TopUpNetAdapter


def test_factory_returns_electroco_adapter(monkeypatch):

    # Arrange
    monkeypatch.setenv(
        "ELECTROCO_URL",
        "http://electroco:8001"
    )

    # Act
    adapter = BillerFactory.get_adapter("ELECTROCO")

    # Assert
    assert isinstance(adapter, ElectroCoAdapter)


def test_factory_returns_aquaco_adapter(monkeypatch):

    # Arrange
    monkeypatch.setenv(
        "AQUACO_URL",
        "http://aquaco:8002"
    )

    # Act
    adapter = BillerFactory.get_adapter("AQUACO")

    # Assert
    assert isinstance(adapter, AquaCoAdapter)


def test_factory_returns_topupnet_adapter(monkeypatch):

    # Arrange
    monkeypatch.setenv(
        "TOPUPNET_URL",
        "http://topupnet:8003"
    )

    monkeypatch.setenv(
        "TOPUPNET_CALLBACK_URL",
        "http://localhost:8000/callback"
    )

    # Act
    adapter = BillerFactory.get_adapter("TOPUPNET")

    # Assert
    assert isinstance(adapter, TopUpNetAdapter)


def test_factory_rejects_unknown_biller():

    # Act & Assert
    with pytest.raises(ValueError):

        BillerFactory.get_adapter("UNKNOWN")