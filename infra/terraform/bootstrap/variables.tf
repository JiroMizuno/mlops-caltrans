# Level 3 · Aware
# Inputs for the bootstrap. Only allowed_account_id has no default; set it in
# account.auto.tfvars (gitignored) — see account.auto.tfvars.example.

variable "project" {
  description = "Project name; used as a prefix in resource names and tags."
  type        = string
  default     = "traffic-mlops"

  # It ends up in an S3 bucket name, which only allows lowercase, digits and hyphens.
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$", var.project))
    error_message = "project must be 3-32 chars: lowercase letters, digits and hyphens."
  }
}

variable "region" {
  description = "AWS region for all bootstrap resources."
  type        = string
  default     = "ap-northeast-1"
}

variable "allowed_account_id" {
  description = "The only AWS account ID this configuration may run against."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.allowed_account_id))
    error_message = "allowed_account_id must be a 12-digit AWS account ID."
  }
}
