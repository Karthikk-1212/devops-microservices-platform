import json
import logging
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager

import boto3
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from redis import Redis
from redis.exceptions import RedisError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("payment-service")

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")
SQS_QUEUE_URL = os.getenv("SQS_QUEUE_URL")
ENABLE_SQS_CONSUMER = os.getenv("ENABLE_SQS_CONSUMER", "false").lower() == "true"
IDEMPOTENCY_TTL = int(os.getenv("IDEMPOTENCY_TTL", "86400"))

redis_client = Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379/0"),
    decode_responses=True
)

_stop_event = threading.Event()


class PaymentRequest(BaseModel):
    order_id: int
    customer_id: str
    amount: float = Field(gt=0)


class PaymentInProgress(Exception):
    pass


def process_payment(request: PaymentRequest, idempotency_key: str):
    if not idempotency_key or not idempotency_key.strip():
        raise ValueError("Idempotency key is required")

    redis_key = f"payment:{idempotency_key}"

    payment = {
        "payment_id": str(uuid.uuid4()),
        "order_id": request.order_id,
        "customer_id": request.customer_id,
        "amount": request.amount,
        "status": "COMPLETED"
    }

    try:
        created = redis_client.set(
            redis_key,
            json.dumps({"status": "PROCESSING"}),
            nx=True,
            ex=IDEMPOTENCY_TTL
        )

        if not created:
            existing = redis_client.get(redis_key)

            if existing:
                existing_data = json.loads(existing)

                if existing_data.get("status") == "COMPLETED":
                    existing_data["duplicate"] = True
                    return existing_data

            raise PaymentInProgress(
                "Payment is already being processed"
            )

        # Demo only: replace this with a real payment provider.
        redis_client.set(
            redis_key,
            json.dumps(payment),
            ex=IDEMPOTENCY_TTL
        )

        logger.info("Payment completed: %s", json.dumps(payment))
        return payment

    except RedisError:
        logger.exception("Redis operation failed")
        raise


def process_sqs_message(message):
    body = json.loads(message["Body"])

    # SNS is configured for raw message delivery, so Body should
    # contain the event JSON directly, not an SNS envelope.
    if body.get("event_type") != "OrderCreated":
        raise ValueError(
            f"Unsupported event type: {body.get('event_type')}"
        )

    request = PaymentRequest(
        order_id=body["order_id"],
        customer_id=body["customer_id"],
        amount=body["total_amount"]
    )

    # An order gets one payment identity, even if SQS redelivers
    # the same event or the event is published more than once.
    idempotency_key = f"order-{request.order_id}"

    result = process_payment(request, idempotency_key)

    logger.info(
        "Processed OrderCreated event_id=%s order_id=%s duplicate=%s",
        body.get("event_id"),
        request.order_id,
        result.get("duplicate", False)
    )


def run_sqs_consumer():
    logger.info("Payment SQS consumer starting")

    try:
        sqs = boto3.client("sqs", region_name=AWS_REGION)
    except Exception:
        logger.exception("Could not create SQS client")
        return

    logger.info("Payment SQS consumer polling queue")

    while not _stop_event.is_set():
        try:
            response = sqs.receive_message(
                QueueUrl=SQS_QUEUE_URL,
                MaxNumberOfMessages=10,
                WaitTimeSeconds=20,
                VisibilityTimeout=60,
                AttributeNames=["ApproximateReceiveCount"]
            )

            for message in response.get("Messages", []):
                if _stop_event.is_set():
                    break

                try:
                    process_sqs_message(message)

                    # Delete only after successful processing.
                    sqs.delete_message(
                        QueueUrl=SQS_QUEUE_URL,
                        ReceiptHandle=message["ReceiptHandle"]
                    )

                    logger.info(
                        "Deleted successfully processed SQS message %s",
                        message["MessageId"]
                    )

                except Exception:
                    # Leave the message in SQS. It will become visible
                    # again after the visibility timeout and be retried.
                    logger.exception(
                        "Payment message processing failed; message will retry"
                    )

        except Exception:
            logger.exception("SQS polling failed; retrying in 5 seconds")
            _stop_event.wait(5)

    logger.info("Payment SQS consumer stopped")


@asynccontextmanager
async def lifespan(app: FastAPI):
    consumer_thread = None
    _stop_event.clear()

    if ENABLE_SQS_CONSUMER:
        if not SQS_QUEUE_URL:
            raise RuntimeError(
                "SQS_QUEUE_URL is required when ENABLE_SQS_CONSUMER=true"
            )

        consumer_thread = threading.Thread(
            target=run_sqs_consumer,
            name="payment-sqs-consumer",
            daemon=True
        )
        consumer_thread.start()
    else:
        logger.info("Payment SQS consumer disabled")

    yield

    _stop_event.set()

    if consumer_thread:
        consumer_thread.join(timeout=25)


app = FastAPI(
    title="Payment Service",
    version="1.0.0",
    lifespan=lifespan
)


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "payment-service"
    }


@app.get("/ready")
def ready():
    try:
        redis_client.ping()
        return {"status": "ready"}
    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="Redis unavailable"
        )


@app.post("/payments")
def create_payment(
    request: PaymentRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key")
):
    if not idempotency_key.strip():
        raise HTTPException(
            status_code=400,
            detail="Empty idempotency key"
        )

    try:
        return process_payment(request, idempotency_key)

    except PaymentInProgress:
        raise HTTPException(
            status_code=409,
            detail="Payment is already being processed"
        )

    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="Payment service unavailable"
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )
