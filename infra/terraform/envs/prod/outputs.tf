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

output "frames_bucket" {
  description = "Harvested camera frames; expire after 30 days."
  value       = module.s3.bucket_names["frames"]
}

output "artifacts_bucket" {
  description = "Datasets, models, MLflow and Argo artifacts, backups."
  value       = module.s3.bucket_names["artifacts"]
}

output "control_instance_id" {
  description = "Target for aws ssm start-session."
  value       = aws_instance.control.id
}

output "inference_asg_name" {
  description = "Auto Scaling group that keeps the inference node running."
  value       = aws_autoscaling_group.inference.name
}
