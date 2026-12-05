import os
import uuid
import json
import logging

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from redis import Redis
from redis.exceptions import RedisError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("payment-service")

app = FastAPI(title="Payment Service")

redis_client = Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379/0"),
    decode_responses=True
)


class PaymentRequest(BaseModel):
    order_id: int
    customer_id: str
    amount: float = Field(gt=0)


@app.get("/health")
def health():
    return {"status": "healthy", "service": "payment-service"}


@app.get("/ready")
def ready():
    try:
        redis_client.ping()
        return {"status": "ready"}
    except RedisError:
        raise HTTPException(status_code=503, detail="Redis unavailable")


@app.post("/payments")
def create_payment(
    request: PaymentRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key")
):
    if not idempotency_key.strip():
        raise HTTPException(status_code=400, detail="Empty idempotency key")

    key = f"payment:{idempotency_key}"

    try:
        payment_id = str(uuid.uuid4())
        payment = {
            "payment_id": payment_id,
            "order_id": request.order_id,
            "customer_id": request.customer_id,
            "amount": request.amount,
            "status": "COMPLETED"
        }

        created = redis_client.set(
            key,
            json.dumps({"status": "PROCESSING"}),
            nx=True,
            ex=86400
        )

        if not created:
            existing = redis_client.get(key)

            if existing:
                existing_data = json.loads(existing)
                if existing_data.get("status") == "COMPLETED":
                    existing_data["duplicate"] = True
                    return existing_data

            raise HTTPException(
                status_code=409,
                detail="Payment is already being processed"
            )

        # Demo only: replace with a real payment provider integration.
        redis_client.set(key, json.dumps(payment), ex=86400)

        logger.info("PaymentCompleted: %s", json.dumps(payment))
        return payment

    except RedisError:
        logger.exception("Redis operation failed")
        raise HTTPException(status_code=503, detail="Payment service unavailable")
