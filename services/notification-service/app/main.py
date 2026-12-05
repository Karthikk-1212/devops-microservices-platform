import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)
logger = logging.getLogger("notification-service")

app = FastAPI(
    title="Notification Service",
    version="1.0.0"
)

notifications = {}


class NotificationRequest(BaseModel):
    event_id: str
    order_id: int
    customer_id: str
    message: str = Field(min_length=1, max_length=500)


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
    # Prevent duplicate notifications for the same event.
    if request.event_id in notifications:
        return {
            "status": "already_processed",
            "duplicate": True,
            "event_id": request.event_id
        }

    notification_id = str(uuid.uuid4())

    notification = {
        "notification_id": notification_id,
        "event_id": request.event_id,
        "order_id": request.order_id,
        "customer_id": request.customer_id,
        "message": request.message,
        "status": "LOGGED",
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    notifications[request.event_id] = notification

    logger.info(
        "Notification recorded: %s",
        notification
    )

    return {
        "status": "accepted",
        "duplicate": False,
        "notification": notification
    }


@app.get("/notifications/{event_id}")
def get_notification(event_id: str):
    notification = notifications.get(event_id)

    if not notification:
        raise HTTPException(
            status_code=404,
            detail="Notification not found"
        )

    return notification
