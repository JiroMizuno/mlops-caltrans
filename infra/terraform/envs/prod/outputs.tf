# Level 3 · Aware
output "vpc_id" {
  description = "VPC ID."
  value       = module.vpc.vpc_id
}

output "node_security_group_id" {
  description = "Security group for every k3s node."
  value       = module.vpc.node_security_group_id
}

output "ecr_repository_urls" {
  description = "Image name => ECR URL."
  value       = module.ecr.repository_urls
}
