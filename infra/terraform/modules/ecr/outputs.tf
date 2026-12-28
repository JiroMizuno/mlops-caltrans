output "repository_urls" {
  description = "Image name => URL to push to and pull from."
  value       = { for name, repo in aws_ecr_repository.this : name => repo.repository_url }
}

output "repository_arns" {
  description = "Image name => ARN, for least-privilege push (ci) and pull (node) policies."
  value       = { for name, repo in aws_ecr_repository.this : name => repo.arn }
}
