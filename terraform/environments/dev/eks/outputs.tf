output "cluster_name" {
  value = module.eks.cluster_name
}

output "cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "cluster_version" {
  value = module.eks.cluster_version
}

output "oidc_provider_arn" {
  value = module.eks.oidc_provider_arn
}

output "on_demand_node_group" {
  value = module.eks.eks_managed_node_groups["on_demand"].node_group_id
}

output "spot_node_group" {
  value = module.eks.eks_managed_node_groups["spot"].node_group_id
}
