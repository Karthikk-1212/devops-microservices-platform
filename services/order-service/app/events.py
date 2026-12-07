import json
import logging
import os

import boto3

logger = logging.getLogger(__name__)

TOPIC_ARN = os.getenv("ORDER_EVENTS_TOPIC_ARN")
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")


def publish_event(event):
    if not TOPIC_ARN:
        logger.info(
            "Local event publication (SNS not configured): %s",
            json.dumps(event)
        )
        return {"mode": "local"}

    sns = boto3.client("sns", region_name=AWS_REGION)

    response = sns.publish(
        TopicArn=TOPIC_ARN,
        Message=json.dumps(event),
        MessageAttributes={
            "event_type": {
                "DataType": "String",
                "StringValue": event["event_type"]
            },
            "event_id": {
                "DataType": "String",
                "StringValue": event["event_id"]
            }
        }
    )

    logger.info("SNS event published: %s", response["MessageId"])
    return response
