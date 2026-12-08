# Level 3 · Aware
# Outputs used to wire every stack to the state bucket.

output "state_bucket_name" {
  description = "Name of the Terraform state bucket."
  value       = aws_s3_bucket.state.bucket
}

# Shared partial backend config. Write it with:
#   terraform output -raw backend_hcl > ../backend.hcl
# Each stack's backend.tf sets only its own `key`.
output "backend_hcl" {
  description = "Contents for infra/terraform/backend.hcl (gitignored)."
  value       = <<-EOT
    bucket       = "${aws_s3_bucket.state.bucket}"
    region       = "${var.region}"
    encrypt      = true
    use_lockfile = true
  EOT
}
