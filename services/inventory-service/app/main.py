from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import select, update

from .database import Base, engine, get_db
from .models import Inventory, StockReservation
from .schemas import InventoryCreate, ReservationRequest

app = FastAPI(title="Inventory Service")

Base.metadata.create_all(bind=engine)


@app.get("/health")
def health():
    return {"status": "healthy", "service": "inventory-service"}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ready"}


@app.post("/inventory")
def add_inventory(
    request: InventoryCreate,
    db: Session = Depends(get_db)
):
    item = db.execute(
        select(Inventory)
        .where(Inventory.product_id == request.product_id)
        .with_for_update()
    ).scalar_one_or_none()

    if item:
        item.available_quantity = request.quantity
    else:
        item = Inventory(
            product_id=request.product_id,
            available_quantity=request.quantity
        )
        db.add(item)

    db.commit()
    db.refresh(item)

    return {
        "product_id": item.product_id,
        "available_quantity": item.available_quantity
    }


@app.get("/inventory/{product_id}")
def get_inventory(product_id: str, db: Session = Depends(get_db)):
    item = db.execute(
        select(Inventory).where(Inventory.product_id == product_id)
    ).scalar_one_or_none()

    if not item:
        raise HTTPException(status_code=404, detail="Product not found")

    return {
        "product_id": item.product_id,
        "available_quantity": item.available_quantity
    }


@app.post("/reservations")
def reserve_stock(
    request: ReservationRequest,
    db: Session = Depends(get_db)
):
    existing = db.execute(
        select(StockReservation)
        .where(StockReservation.order_id == request.order_id)
    ).scalar_one_or_none()

    if existing:
        if (
            existing.product_id != request.product_id
            or existing.quantity != request.quantity
        ):
            raise HTTPException(
                status_code=409,
                detail="Order already has a different reservation"
            )

        return {
            "order_id": existing.order_id,
            "status": existing.status,
            "duplicate": True
        }

    result = db.execute(
        update(Inventory)
        .where(
            Inventory.product_id == request.product_id,
            Inventory.available_quantity >= request.quantity
        )
        .values(
            available_quantity=Inventory.available_quantity - request.quantity
        )
    )

    if result.rowcount == 0:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Insufficient stock or product not found"
        )

    reservation = StockReservation(
        order_id=request.order_id,
        product_id=request.product_id,
        quantity=request.quantity,
        status="RESERVED"
    )

    db.add(reservation)
    db.commit()

    return {
        "order_id": request.order_id,
        "product_id": request.product_id,
        "quantity": request.quantity,
        "status": "RESERVED",
        "duplicate": False
    }
