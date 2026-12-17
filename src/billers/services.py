from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Biller
from .schemas import BillerCreate, BillerUpdate


class BillerError(Exception):
    pass


def create_biller(db: Session, data: BillerCreate):

    # Check if the biller code already exists
    existing = db.scalar(
        select(Biller).where(Biller.code == data.code)
    )

    if existing:
        raise BillerError("Biller code already exists.")

    # Validate the amount range
    if data.min_amount > data.max_amount:
        raise BillerError("Minimum amount cannot exceed maximum amount.")

    # Create a new biller record
    biller = Biller(**data.model_dump())

    db.add(biller)
    db.commit()
    db.refresh(biller)

    return biller


def get_all_billers(db: Session):

    # Return all registered billers
    return db.scalars(
        select(Biller)
    ).all()


def get_active_billers(db: Session):

    # Return only active billers
    return db.scalars(
        select(Biller).where(Biller.is_active.is_(True))
    ).all()


def get_biller_by_id(db: Session, biller_id: int):

    biller = db.get(Biller, biller_id)

    if not biller:
        raise BillerError("Biller not found.")

    return biller


def update_biller(db: Session, biller_id: int, data: BillerUpdate):

    biller = get_biller_by_id(db, biller_id)

    # Get only the fields provided by the admin
    update_data = data.model_dump(exclude_unset=True)

    new_min = update_data.get("min_amount", biller.min_amount)
    new_max = update_data.get("max_amount", biller.max_amount)

    if new_min > new_max:
        raise BillerError("Minimum amount cannot exceed maximum amount.")

    for key, value in update_data.items():
        setattr(biller, key, value)

    db.commit()
    db.refresh(biller)

    return biller


def disable_biller(db: Session, biller_id: int):

    biller = get_biller_by_id(db, biller_id)

    # Disable the biller without deleting its data
    biller.is_active = False

    db.commit()
    db.refresh(biller)

    return biller