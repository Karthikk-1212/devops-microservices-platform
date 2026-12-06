variable "aws_region" {
  description = "AWS region for the messaging infrastructure"
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Project name used in resource names"
  type        = string
  default     = "devops-platform"
}

variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "message_retention_seconds" {
  description = "How long SQS retains messages"
  type        = number
  default     = 345600
}
