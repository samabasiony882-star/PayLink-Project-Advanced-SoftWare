from decimal import Decimal

import pytest

from src.billers import services
from src.billers.models import Biller
from src.billers.schemas import BillerCreate, BillerUpdate


# Helper function to create test biller data
def create_test_biller_data(code="ELECTROCO"):

    return BillerCreate(
        code=code,
        name="ElectroCo",
        service_type="ELECTRICITY",
        protocol="REST_JSON",
        required_fields={"meter_number": "string"},
        min_amount=Decimal("10.00"),
        max_amount=Decimal("10000.00")
    )


def test_create_biller(db_session):

    # Arrange
    data = create_test_biller_data()

    # Act
    result = services.create_biller(db_session, data)

    # Assert
    assert result.id is not None
    assert result.code == "ELECTROCO"
    assert result.name == "ElectroCo"
    assert result.is_active is True


def test_create_duplicate_biller(db_session):

    # Arrange
    data = create_test_biller_data()

    services.create_biller(db_session, data)

    # Act & Assert
    with pytest.raises(services.BillerError):
        services.create_biller(db_session, data)


def test_create_biller_with_invalid_amount_range(db_session):

    # Arrange
    data = create_test_biller_data()

    data = data.model_copy(
        update={
            "min_amount": Decimal("20000.00"),
            "max_amount": Decimal("10000.00")
        }
    )

    # Act & Assert
    with pytest.raises(services.BillerError):
        services.create_biller(db_session, data)


def test_get_all_billers(db_session):

    # Arrange
    services.create_biller(
        db_session,
        create_test_biller_data("ELECTROCO")
    )

    services.create_biller(
        db_session,
        create_test_biller_data("AQUACO").model_copy(
            update={"name": "AquaCo"}
        )
    )

    # Act
    result = services.get_all_billers(db_session)

    # Assert
    assert len(result) == 2


def test_get_active_billers(db_session):

    # Arrange
    first = services.create_biller(
        db_session,
        create_test_biller_data("ELECTROCO")
    )

    second = services.create_biller(
        db_session,
        create_test_biller_data("AQUACO").model_copy(
            update={"name": "AquaCo"}
        )
    )

    second.is_active = False
    db_session.commit()

    # Act
    result = services.get_active_billers(db_session)

    # Assert
    assert len(result) == 1
    assert result[0].code == "ELECTROCO"


def test_get_biller_by_id(db_session):

    # Arrange
    biller = services.create_biller(
        db_session,
        create_test_biller_data()
    )

    # Act
    result = services.get_biller_by_id(
        db_session,
        biller.id
    )

    # Assert
    assert result.id == biller.id
    assert result.code == "ELECTROCO"


def test_get_non_existing_biller(db_session):

    # Act & Assert
    with pytest.raises(services.BillerError):
        services.get_biller_by_id(db_session, 999)


def test_update_biller(db_session):

    # Arrange
    biller = services.create_biller(
        db_session,
        create_test_biller_data()
    )

    update_data = BillerUpdate(
        name="ElectroCo Updated"
    )

    # Act
    result = services.update_biller(
        db_session,
        biller.id,
        update_data
    )

    # Assert
    assert result.name == "ElectroCo Updated"


def test_update_biller_with_invalid_amount_range(db_session):

    # Arrange
    biller = services.create_biller(
        db_session,
        create_test_biller_data()
    )

    update_data = BillerUpdate(
        min_amount=Decimal("20000.00")
    )

    # Act & Assert
    with pytest.raises(services.BillerError):
        services.update_biller(
            db_session,
            biller.id,
            update_data
        )


def test_disable_biller(db_session):

    # Arrange
    biller = services.create_biller(
        db_session,
        create_test_biller_data()
    )

    # Act
    result = services.disable_biller(
        db_session,
        biller.id
    )

    # Assert
    assert result.is_active is False