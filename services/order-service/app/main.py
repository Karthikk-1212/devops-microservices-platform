from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.events import publish_order_created
from app.models import Order
from app.schemas import OrderCreate, OrderResponse

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Order Service",
    version="1.0.0"
)


@app.get("/health")
def health():
    return {"status": "healthy", "service": "order-service"}


@app.get("/ready")
def readiness(db: Session = Depends(get_db)):
    try:
        db.execute(__import__("sqlalchemy").text("SELECT 1"))
        return {"status": "ready"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")


@app.post("/orders", response_model=OrderResponse, status_code=201)
def create_order(
    payload: OrderCreate,
    db: Session = Depends(get_db)
):
    order = Order(**payload.model_dump())

    try:
        db.add(order)
        db.commit()
        db.refresh(order)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Order creation failed")

    try:
        publish_order_created(order)
    except Exception:
        # Order is saved; event delivery will be improved using
        # the transactional outbox pattern in a later milestone.
        raise HTTPException(
            status_code=503,
            detail="Order saved but event publication failed"
        )

    return order


@app.get("/orders/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db)
):
    order = db.query(Order).filter(Order.id == order_id).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    return order
