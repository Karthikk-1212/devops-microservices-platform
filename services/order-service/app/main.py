import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import Base, engine, get_db
from app.models import Order, OutboxEvent
from app.outbox_worker import start_worker, stop_worker
from app.schemas import OrderCreate, OrderResponse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker_thread = start_worker()
    logger.info("Order Service started with transactional outbox")

    try:
        yield
    finally:
        stop_worker(worker_thread)


app = FastAPI(
    title="Order Service",
    version="1.0.0",
    lifespan=lifespan
)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "order-service"
    }


@app.get("/ready")
def readiness(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable"
        )


@app.post("/orders", response_model=OrderResponse, status_code=201)
def create_order(
    payload: OrderCreate,
    db: Session = Depends(get_db)
):
    event_id = str(uuid.uuid4())

    try:
        order = Order(**payload.model_dump())

        db.add(order)
        db.flush()

        event_payload = {
            "event_id": event_id,
            "event_type": "OrderCreated",
            "event_version": "1.0",
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "order_id": order.id,
            "customer_id": order.customer_id,
            "product_id": order.product_id,
            "quantity": order.quantity,
            "total_amount": order.total_amount
        }

        outbox_event = OutboxEvent(
            event_id=event_id,
            event_type="OrderCreated",
            payload=event_payload,
            status="PENDING"
        )

        db.add(outbox_event)

        # Order and event are committed atomically.
        db.commit()
        db.refresh(order)

        logger.info(
            "Order %s created with outbox event %s",
            order.id,
            event_id
        )

        return order

    except Exception:
        db.rollback()
        logger.exception("Order creation failed")

        raise HTTPException(
            status_code=500,
            detail="Order creation failed"
        )


@app.get("/orders/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: int,
    db: Session = Depends(get_db)
):
    order = (
        db.query(Order)
        .filter(Order.id == order_id)
        .first()
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    return order
