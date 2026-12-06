output "sns_topic_arn" {
  description = "SNS topic ARN for order-created events"
  value       = aws_sns_topic.order_events.arn
}

output "consumer_queue_urls" {
  description = "SQS consumer queue URLs"
  value = {
    for name, queue in aws_sqs_queue.consumer :
    name => queue.url
  }
}

output "consumer_queue_arns" {
  description = "SQS consumer queue ARNs"
  value = {
    for name, queue in aws_sqs_queue.consumer :
    name => queue.arn
  }
}

output "dead_letter_queue_urls" {
  description = "SQS dead-letter queue URLs"
  value = {
    for name, queue in aws_sqs_queue.dead_letter :
    name => queue.url
  }
}
