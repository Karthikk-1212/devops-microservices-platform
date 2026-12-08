data "terraform_remote_state" "network" {
  backend = "s3"

  config = {
    bucket = "devops-platform-tfstate-008300324837-ap-south-1"
    key    = "networking/dev/terraform.tfstate"
    region = "ap-south-1"
  }
}

locals {
  cluster_name = "${var.project_name}-${var.environment}"
}

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "21.30.2"

  name               = local.cluster_name
  kubernetes_version = var.kubernetes_version

  vpc_id     = data.terraform_remote_state.network.outputs.vpc_id
  subnet_ids = data.terraform_remote_state.network.outputs.private_subnet_ids

  # Private access is enabled for workloads inside the VPC.
  # Public access is restricted to the administrator IP.
  endpoint_private_access      = true
  endpoint_public_access       = true
  endpoint_public_access_cidrs = ["${var.admin_public_ip}/32"]

  # Enable IAM Roles for Service Accounts.
  enable_irsa = true

  authentication_mode = "API"

  # Give the EC2 administrator role cluster-admin permissions.
  access_entries = {
    ec2_admin = {
      principal_arn = "arn:aws:iam::008300324837:role/DevOpsEC2Role"

      policy_associations = {
        cluster_admin = {
          policy_arn = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

          access_scope = {
            type = "cluster"
          }
        }
      }
    }
  }

  enabled_log_types = [
    "api",
    "audit",
    "authenticator",
    "controllerManager",
    "scheduler"
  ]

  cloudwatch_log_group_retention_in_days = 7

  addons = {
    vpc-cni = {
      most_recent    = true
      before_compute = true
    }

    kube-proxy = {
      most_recent = true
    }

    coredns = {
      most_recent = true
    }

    eks-pod-identity-agent = {
      most_recent    = true
      before_compute = true
    }
  }

  eks_managed_node_groups = {
    on_demand = {
      name           = "dev-on-demand"
      capacity_type  = "ON_DEMAND"
      instance_types = ["c7i-flex.large"]
      ami_type       = "AL2023_x86_64_STANDARD"

      min_size     = 1
      max_size     = 2
      desired_size = 1

      disk_size = 30

      labels = {
        capacity = "on-demand"
        workload = "general"
      }
    }

    spot = {
      name           = "dev-spot"
      capacity_type  = "SPOT"
      instance_types = ["t3.medium"]
      ami_type       = "AL2023_x86_64_STANDARD"

      min_size     = 0
      max_size     = 2
      desired_size = 0

      disk_size = 30

      labels = {
        capacity = "spot"
        workload = "general"
      }
    }
  }

  tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "Terraform"
  }
}
