import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import Base, engine, get_db, SessionLocal
from .models import Inventory, StockReservation
from .schemas import InventoryCreate, ReservationRequest


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("inventory-service")

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
SQS_QUEUE_URL = os.getenv("SQS_QUEUE_URL")
ENABLE_SQS_CONSUMER = os.getenv(
    "ENABLE_SQS_CONSUMER", "false"
).lower() == "true"

stop_event = threading.Event()
consumer_thread = None


class ReservationConflict(Exception):
    pass


def reserve_stock(db: Session, order_id: int, product_id: str, quantity: int):
    """
    Reserve stock exactly once per order.

    The inventory decrement and reservation insert share one
    database transaction. The unique order_id constraint protects
    against concurrent duplicate requests.
    """

    existing = db.execute(
        select(StockReservation).where(
            StockReservation.order_id == order_id
        )
    ).scalar_one_or_none()

    if existing:
        if (
            existing.product_id != product_id
            or existing.quantity != quantity
        ):
            raise ReservationConflict(
                "Order already has a different reservation"
            )

        return {
            "order_id": existing.order_id,
            "product_id": existing.product_id,
            "quantity": existing.quantity,
            "status": existing.status,
            "duplicate": True,
        }

    try:
        result = db.execute(
            update(Inventory)
            .where(
                Inventory.product_id == product_id,
                Inventory.available_quantity >= quantity,
            )
            .values(
                available_quantity=(
                    Inventory.available_quantity - quantity
                )
            )
        )

        if result.rowcount == 0:
            # Persist a terminal business outcome. This prevents
            # an insufficient-stock event from retrying forever.
            reservation = StockReservation(
                order_id=order_id,
                product_id=product_id,
                quantity=quantity,
                status="REJECTED",
            )
            db.add(reservation)
        else:
            reservation = StockReservation(
                order_id=order_id,
                product_id=product_id,
                quantity=quantity,
                status="RESERVED",
            )
            db.add(reservation)

        db.commit()
        db.refresh(reservation)

        return {
            "order_id": reservation.order_id,
            "product_id": reservation.product_id,
            "quantity": reservation.quantity,
            "status": reservation.status,
            "duplicate": False,
        }

    except IntegrityError:
        # A concurrent request may have inserted this order first.
        # Roll back also reverses this transaction's stock decrement.
        db.rollback()

        existing = db.execute(
            select(StockReservation).where(
                StockReservation.order_id == order_id
            )
        ).scalar_one_or_none()

        if existing:
            if (
                existing.product_id != product_id
                or existing.quantity != quantity
            ):
                raise ReservationConflict(
                    "Order already has a different reservation"
                )

            return {
                "order_id": existing.order_id,
                "product_id": existing.product_id,
                "quantity": existing.quantity,
                "status": existing.status,
                "duplicate": True,
            }

        raise


def process_sqs_message(message_body: str):
    """
    Process one OrderCreated event and persist its reservation
    before allowing the SQS message to be deleted.
    """

    event = json.loads(message_body)

    # Support SNS envelopes too, in case raw message delivery
    # is disabled in a future environment.
    if isinstance(event, dict) and "Message" in event:
        event = json.loads(event["Message"])

    if not isinstance(event, dict):
        raise ValueError("Event must be a JSON object")

    event_type = event.get("event_type")

    if event_type != "OrderCreated":
        logger.info(
            "Ignoring unsupported event type: %s",
            event_type,
        )
        return

    order_id = int(event["order_id"])
    product_id = str(event["product_id"])
    quantity = int(event["quantity"])

    if order_id <= 0 or not product_id or quantity <= 0:
        raise ValueError("Invalid order reservation data")

    db = SessionLocal()

    try:
        result = reserve_stock(
            db=db,
            order_id=order_id,
            product_id=product_id,
            quantity=quantity,
        )

        logger.info(
            "Processed OrderCreated event_id=%s order_id=%s "
            "status=%s duplicate=%s",
            event.get("event_id", "unknown"),
            order_id,
            result["status"],
            result["duplicate"],
        )
    finally:
        db.close()


def run_sqs_consumer():
    logger.info("Inventory SQS consumer starting")

    sqs = boto3.client(
        "sqs",
        region_name=AWS_REGION,
    )

    logger.info("Inventory SQS consumer polling queue")

    while not stop_event.is_set():
        try:
            response = sqs.receive_message(
                QueueUrl=SQS_QUEUE_URL,
                MaxNumberOfMessages=10,
                WaitTimeSeconds=20,
                VisibilityTimeout=60,
            )

            for message in response.get("Messages", []):
                if stop_event.is_set():
                    break

                receipt_handle = message["ReceiptHandle"]

                try:
                    process_sqs_message(message["Body"])

                    # Delete only after successful processing
                    # and database commit.
                    sqs.delete_message(
                        QueueUrl=SQS_QUEUE_URL,
                        ReceiptHandle=receipt_handle,
                    )

                    logger.info(
                        "Deleted successfully processed SQS message %s",
                        message.get("MessageId"),
                    )

                except (ValueError, KeyError, ReservationConflict):
                    logger.exception(
                        "Permanent event processing error. "
                        "Leaving message for DLQ redrive: %s",
                        message.get("MessageId"),
                    )

                except Exception:
                    logger.exception(
                        "Failed to process SQS message %s. "
                        "Message will be retried.",
                        message.get("MessageId"),
                    )

        except (BotoCoreError, ClientError):
            logger.exception("AWS SQS polling error")
            stop_event.wait(5)

        except Exception:
            logger.exception("Unexpected SQS consumer error")
            stop_event.wait(5)

    logger.info("Inventory SQS consumer stopped")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global consumer_thread

    Base.metadata.create_all(bind=engine)

    if ENABLE_SQS_CONSUMER:
        if not SQS_QUEUE_URL:
            raise RuntimeError(
                "SQS_QUEUE_URL is required when the consumer is enabled"
            )

        stop_event.clear()
        consumer_thread = threading.Thread(
            target=run_sqs_consumer,
            name="inventory-sqs-consumer",
            daemon=True,
        )
        consumer_thread.start()
    else:
        logger.info("Inventory SQS consumer disabled")

    yield

    stop_event.set()

    if consumer_thread and consumer_thread.is_alive():
        consumer_thread.join(timeout=25)


app = FastAPI(
    title="Inventory Service",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "inventory-service",
    }


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ready"}


@app.post("/inventory")
def add_inventory(
    request: InventoryCreate,
    db: Session = Depends(get_db),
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
            available_quantity=request.quantity,
        )
        db.add(item)

    db.commit()
    db.refresh(item)

    return {
        "product_id": item.product_id,
        "available_quantity": item.available_quantity,
    }


@app.get("/inventory/{product_id}")
def get_inventory(
    product_id: str,
    db: Session = Depends(get_db),
):
    item = db.execute(
        select(Inventory).where(
            Inventory.product_id == product_id
        )
    ).scalar_one_or_none()

    if not item:
        raise HTTPException(
            status_code=404,
            detail="Product not found",
        )

    return {
        "product_id": item.product_id,
        "available_quantity": item.available_quantity,
    }


@app.post("/reservations")
def reserve_stock_endpoint(
    request: ReservationRequest,
    db: Session = Depends(get_db),
):
    try:
        result = reserve_stock(
            db=db,
            order_id=request.order_id,
            product_id=request.product_id,
            quantity=request.quantity,
        )
    except ReservationConflict as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )

    if result["status"] == "REJECTED":
        raise HTTPException(
            status_code=409,
            detail="Insufficient stock or product not found",
        )

    return result
