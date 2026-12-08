variable "aws_region" {
  type    = string
  default = "ap-south-1"
}

variable "project_name" {
  type    = string
  default = "devops-platform"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "kubernetes_version" {
  type    = string
  default = "1.37"
}

variable "admin_public_ip" {
  description = "Public IPv4 address allowed to access the EKS Kubernetes API"
  type        = string

  validation {
    condition     = can(cidrnetmask("${var.admin_public_ip}/32"))
    error_message = "Provide a valid public IPv4 address without a CIDR suffix."
  }
}
