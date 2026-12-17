from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db

from . import schemas, services
from .services import BillerError


router = APIRouter(
    prefix="/api/v1/billers",
    tags=["Biller Catalog"]
)


@router.post("/", response_model=schemas.BillerResponse, status_code=201)
def create_biller(
    data: schemas.BillerCreate,
    db: Session = Depends(get_db)
):

    try:
        return services.create_biller(db, data)

    except BillerError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/", response_model=list[schemas.BillerResponse])
def get_all_billers(db: Session = Depends(get_db)):

    return services.get_all_billers(db)


@router.get("/active", response_model=list[schemas.BillerResponse])
def get_active_billers(db: Session = Depends(get_db)):

    return services.get_active_billers(db)


@router.get("/{biller_id}", response_model=schemas.BillerResponse)
def get_biller(
    biller_id: int,
    db: Session = Depends(get_db)
):

    try:
        return services.get_biller_by_id(db, biller_id)

    except BillerError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/{biller_id}", response_model=schemas.BillerResponse)
def update_biller(
    biller_id: int,
    data: schemas.BillerUpdate,
    db: Session = Depends(get_db)
):

    try:
        return services.update_biller(db, biller_id, data)

    except BillerError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.patch("/{biller_id}/disable", response_model=schemas.BillerResponse)
def disable_biller(
    biller_id: int,
    db: Session = Depends(get_db)
):

    try:
        return services.disable_biller(db, biller_id)

    except BillerError as exc:
        raise HTTPException(status_code=404, detail=str(exc))