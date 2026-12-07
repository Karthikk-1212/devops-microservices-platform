import logging
import os
import threading
from datetime import datetime, timezone

from app.database import SessionLocal
from app.events import publish_event
from app.models import OutboxEvent

logger = logging.getLogger(__name__)

POLL_INTERVAL = int(os.getenv("OUTBOX_POLL_INTERVAL", "3"))
BATCH_SIZE = int(os.getenv("OUTBOX_BATCH_SIZE", "10"))

_stop_event = threading.Event()


def process_pending_events():
    db = SessionLocal()

    try:
        events = (
            db.query(OutboxEvent)
            .filter(OutboxEvent.status == "PENDING")
            .order_by(OutboxEvent.created_at)
            .with_for_update(skip_locked=True)
            .limit(BATCH_SIZE)
            .all()
        )

        for event in events:
            try:
                publish_event(event.payload)

                event.status = "PUBLISHED"
                event.published_at = datetime.now(timezone.utc)
                event.last_error = None

                logger.info(
                    "Outbox event published: %s",
                    event.event_id
                )

            except Exception as exc:
                event.attempts += 1
                event.last_error = str(exc)[:2000]

                logger.exception(
                    "Failed to publish event %s",
                    event.event_id
                )

        db.commit()

    except Exception:
        db.rollback()
        logger.exception("Outbox processing failed")

    finally:
        db.close()


def run_worker():
    logger.info("Outbox worker started")

    while not _stop_event.is_set():
        process_pending_events()
        _stop_event.wait(POLL_INTERVAL)

    logger.info("Outbox worker stopped")


def start_worker():
    _stop_event.clear()

    thread = threading.Thread(
        target=run_worker,
        name="outbox-worker",
        daemon=True
    )

    thread.start()
    return thread


def stop_worker(thread):
    _stop_event.set()
    thread.join(timeout=10)
