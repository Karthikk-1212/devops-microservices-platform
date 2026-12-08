import json
import logging
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)
logger = logging.getLogger("notification-service")

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
SQS_QUEUE_URL = os.getenv("SQS_QUEUE_URL")
ENABLE_SQS_CONSUMER = os.getenv(
    "ENABLE_SQS_CONSUMER", "false"
).lower() == "true"

stop_event = threading.Event()
consumer_thread = None

# Development-only storage. Replace with a persistent database
# or durable idempotency store before running multiple replicas.
notifications = {}
notifications_lock = threading.Lock()


class NotificationRequest(BaseModel):
    event_id: str
    order_id: int
    customer_id: str
    message: str = Field(min_length=1, max_length=500)


def record_notification(
    event_id: str,
    order_id: int,
    customer_id: str,
    message: str
):
    with notifications_lock:
        existing = notifications.get(event_id)

        if existing:
            return {
                "status": "already_processed",
                "duplicate": True,
                "event_id": event_id
            }

        notification = {
            "notification_id": str(uuid.uuid4()),
            "event_id": event_id,
            "order_id": order_id,
            "customer_id": customer_id,
            "message": message,
            "status": "LOGGED",
            "created_at": datetime.now(timezone.utc).isoformat()
        }

        notifications[event_id] = notification

    logger.info("Notification recorded: %s", notification)

    return {
        "status": "accepted",
        "duplicate": False,
        "notification": notification
    }


def process_order_event(event):
    event_type = event.get("event_type")

    if event_type != "OrderCreated":
        logger.info("Ignoring unsupported event type: %s", event_type)
        return

    event_id = event.get("event_id")
    order_id = event.get("order_id")
    customer_id = event.get("customer_id")

    if not event_id or order_id is None or not customer_id:
        raise ValueError("OrderCreated event is missing required fields")

    message = (
        f"Your order {order_id} has been received successfully."
    )

    result = record_notification(
        event_id=str(event_id),
        order_id=int(order_id),
        customer_id=str(customer_id),
        message=message
    )

    logger.info(
        "Processed OrderCreated event_id=%s order_id=%s duplicate=%s",
        event_id,
        order_id,
        result.get("duplicate", False)
    )


def process_sqs_message(body):
    payload = json.loads(body)

    # Support both SNS raw message delivery and SNS envelopes.
    if isinstance(payload, dict) and "Message" in payload:
        payload = json.loads(payload["Message"])

    if not isinstance(payload, dict):
        raise ValueError("SQS message must contain a JSON object")

    process_order_event(payload)


def run_sqs_consumer():
    logger.info("Notification SQS consumer starting")

    sqs = boto3.client("sqs", region_name=AWS_REGION)

    logger.info("Notification SQS consumer polling queue")

    while not stop_event.is_set():
        try:
            response = sqs.receive_message(
                QueueUrl=SQS_QUEUE_URL,
                MaxNumberOfMessages=10,
                WaitTimeSeconds=20,
                VisibilityTimeout=60
            )

            for message in response.get("Messages", []):
                receipt_handle = message["ReceiptHandle"]
                message_id = message.get("MessageId", "unknown")

                try:
                    process_sqs_message(message["Body"])

                    sqs.delete_message(
                        QueueUrl=SQS_QUEUE_URL,
                        ReceiptHandle=receipt_handle
                    )

                    logger.info(
                        "Deleted successfully processed SQS message %s",
                        message_id
                    )

                except Exception:
                    logger.exception(
                        "Failed to process SQS message %s; "
                        "leaving it for retry",
                        message_id
                    )

        except (BotoCoreError, ClientError):
            logger.exception("AWS SQS polling error")
            stop_event.wait(5)

        except Exception:
            logger.exception("Unexpected SQS consumer error")
            stop_event.wait(5)

    logger.info("Notification SQS consumer stopped")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global consumer_thread

    if ENABLE_SQS_CONSUMER:
        if not SQS_QUEUE_URL:
            raise RuntimeError(
                "SQS_QUEUE_URL is required when "
                "ENABLE_SQS_CONSUMER=true"
            )

        stop_event.clear()

        consumer_thread = threading.Thread(
            target=run_sqs_consumer,
            name="notification-sqs-consumer",
            daemon=True
        )
        consumer_thread.start()
    else:
        logger.info("Notification SQS consumer disabled")

    yield

    if consumer_thread and consumer_thread.is_alive():
        stop_event.set()
        consumer_thread.join(timeout=25)


app = FastAPI(
    title="Notification Service",
    version="1.0.0",
    lifespan=lifespan
)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "notification-service"
    }


@app.get("/ready")
def ready():
    return {"status": "ready"}


@app.post("/notifications")
def send_notification(request: NotificationRequest):
    return record_notification(
        event_id=request.event_id,
        order_id=request.order_id,
        customer_id=request.customer_id,
        message=request.message
    )


@app.get("/notifications/{event_id}")
def get_notification(event_id: str):
    with notifications_lock:
        notification = notifications.get(event_id)

    if not notification:
        raise HTTPException(
            status_code=404,
            detail="Notification not found"
        )

    return notification
