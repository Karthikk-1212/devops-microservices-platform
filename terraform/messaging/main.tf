locals {
  consumers = toset([
    "payment",
    "inventory",
    "notification"
  ])

  name_prefix = "${var.project_name}-${var.environment}"
}

resource "aws_sns_topic" "order_events" {
  name = "${local.name_prefix}-order-events"

  tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "Terraform"
  }
}

resource "aws_sqs_queue" "dead_letter" {
  for_each = local.consumers

  name                      = "${local.name_prefix}-${each.key}-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true

  tags = {
    Project     = var.project_name
    Environment = var.environment
    Purpose     = "DeadLetterQueue"
  }
}

resource "aws_sqs_queue" "consumer" {
  for_each = local.consumers

  name                       = "${local.name_prefix}-${each.key}-queue"
  visibility_timeout_seconds = 60
  message_retention_seconds  = var.message_retention_seconds
  receive_wait_time_seconds  = 20
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dead_letter[each.key].arn
    maxReceiveCount     = 5
  })

  tags = {
    Project     = var.project_name
    Environment = var.environment
    Consumer    = each.key
    ManagedBy   = "Terraform"
  }
}

resource "aws_sqs_queue_policy" "consumer" {
  for_each = local.consumers

  queue_url = aws_sqs_queue.consumer[each.key].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowOnlyOrderEventsTopic"
        Effect = "Allow"
        Principal = {
          Service = "sns.amazonaws.com"
        }
        Action   = "sqs:SendMessage"
        Resource = aws_sqs_queue.consumer[each.key].arn
        Condition = {
          ArnEquals = {
            "aws:SourceArn" = aws_sns_topic.order_events.arn
          }
        }
      }
    ]
  })
}

resource "aws_sns_topic_subscription" "consumer" {
  for_each = local.consumers

  topic_arn            = aws_sns_topic.order_events.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.consumer[each.key].arn
  raw_message_delivery = true

  depends_on = [
    aws_sqs_queue_policy.consumer
  ]
}
