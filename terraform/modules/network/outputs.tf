output "vpc_id" {
  description = "ID of the project VPC"
  value       = aws_vpc.this.id
}

output "vpc_cidr" {
  value = aws_vpc.this.cidr_block
}

output "public_subnet_ids" {
  description = "Public subnet IDs for internet-facing load balancers"
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "Private subnet IDs for EKS workloads"
  value       = aws_subnet.private[*].id
}

output "database_subnet_ids" {
  description = "Isolated subnet IDs for database resources"
  value       = aws_subnet.database[*].id
}

output "availability_zones" {
  value = var.availability_zones
}

output "nat_gateway_id" {
  value = aws_nat_gateway.this.id
}
