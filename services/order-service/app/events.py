import json
import logging
import os
import uuid

import boto3

logger = logging.getLogger(__name__)

TOPIC_ARN = os.getenv("ORDER_EVENTS_TOPIC_ARN")


def publish_order_created(order):
    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": "OrderCreated",
        "order_id": order.id,
        "customer_id": order.customer_id,
        "product_id": order.product_id,
        "quantity": order.quantity,
        "total_amount": order.total_amount,
    }

    if not TOPIC_ARN:
        logger.info("Local event: %s", json.dumps(event))
        return event

    sns = boto3.client("sns")

    sns.publish(
        TopicArn=TOPIC_ARN,
        Message=json.dumps(event),
        MessageAttributes={
            "event_type": {
                "DataType": "String",
                "StringValue": "OrderCreated"
            }
        }
    )

    return event
