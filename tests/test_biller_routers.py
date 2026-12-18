from fastapi.testclient import TestClient

from src.main import app
from src.database import get_db


def create_biller_payload(code="ELECTROCO"):
    return {
        "code": code,
        "name": "ElectroCo",
        "service_type": "ELECTRICITY",
        "protocol": "REST_JSON",
        "required_fields": {
            "meter_number": "string"
        },
        "min_amount": "10.00",
        "max_amount": "10000.00"
    }


def test_create_biller_endpoint(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.post(
        "/api/v1/billers/",
        json=create_biller_payload()
    )

    assert response.status_code == 201
    assert response.json()["code"] == "ELECTROCO"
    assert response.json()["is_active"] is True

    app.dependency_overrides.clear()


def test_create_duplicate_biller_endpoint(db_session):
    from src.billers.services import create_biller
    from src.billers.schemas import BillerCreate

    create_biller(
        db_session,
        BillerCreate(**create_biller_payload())
    )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.post(
        "/api/v1/billers/",
        json=create_biller_payload()
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Biller code already exists."

    app.dependency_overrides.clear()


def test_get_all_billers_endpoint(db_session):
    from src.billers.services import create_biller
    from src.billers.schemas import BillerCreate

    create_biller(
        db_session,
        BillerCreate(**create_biller_payload())
    )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.get("/api/v1/billers/")

    assert response.status_code == 200
    assert len(response.json()) == 1

    app.dependency_overrides.clear()


def test_get_active_billers_endpoint(db_session):
    from src.billers.services import create_biller, disable_biller
    from src.billers.schemas import BillerCreate

    biller = create_biller(
        db_session,
        BillerCreate(**create_biller_payload())
    )

    disable_biller(db_session, biller.id)

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.get("/api/v1/billers/active")

    assert response.status_code == 200
    assert response.json() == []

    app.dependency_overrides.clear()


def test_get_biller_by_id_endpoint(db_session):
    from src.billers.services import create_biller
    from src.billers.schemas import BillerCreate

    biller = create_biller(
        db_session,
        BillerCreate(**create_biller_payload())
    )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.get(f"/api/v1/billers/{biller.id}")

    assert response.status_code == 200
    assert response.json()["id"] == biller.id

    app.dependency_overrides.clear()


def test_get_nonexistent_biller_endpoint(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.get("/api/v1/billers/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Biller not found."

    app.dependency_overrides.clear()


def test_update_biller_endpoint(db_session):
    from src.billers.services import create_biller
    from src.billers.schemas import BillerCreate

    biller = create_biller(
        db_session,
        BillerCreate(**create_biller_payload())
    )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.patch(
        f"/api/v1/billers/{biller.id}",
        json={"name": "Updated ElectroCo"}
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated ElectroCo"

    app.dependency_overrides.clear()


def test_update_biller_invalid_amount_range_endpoint(db_session):
    from src.billers.services import create_biller
    from src.billers.schemas import BillerCreate

    biller = create_biller(
        db_session,
        BillerCreate(**create_biller_payload())
    )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.patch(
        f"/api/v1/billers/{biller.id}",
        json={
            "min_amount": "20000.00",
            "max_amount": "10000.00"
        }
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Minimum amount cannot exceed maximum amount."

    app.dependency_overrides.clear()


def test_disable_biller_endpoint(db_session):
    from src.billers.services import create_biller
    from src.billers.schemas import BillerCreate

    biller = create_biller(
        db_session,
        BillerCreate(**create_biller_payload())
    )

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.patch(
        f"/api/v1/billers/{biller.id}/disable"
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is False

    app.dependency_overrides.clear()


def test_disable_nonexistent_biller_endpoint(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.patch("/api/v1/billers/999/disable")

    assert response.status_code == 404
    assert response.json()["detail"] == "Biller not found."

    app.dependency_overrides.clear()