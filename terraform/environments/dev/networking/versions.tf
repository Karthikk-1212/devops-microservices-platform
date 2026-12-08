terraform {
  required_version = ">= 1.11.0"

  backend "s3" {
    bucket       = "devops-platform-tfstate-008300324837-ap-south-1"
    key          = "networking/dev/terraform.tfstate"
    region       = "ap-south-1"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0, < 7.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}
