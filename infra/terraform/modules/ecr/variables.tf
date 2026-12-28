variable "namespace" {
  description = "Repository name prefix, e.g. traffic-mlops => traffic-mlops/inference."
  type        = string
}

variable "repositories" {
  description = "Image name => how many release images to keep."
  type        = map(object({ keep_last = number }))

  # DECISION: never below 3. A replacement spot node pulls the deployed image from
  # ECR, so expiring it would break serving at the next interruption.
  validation {
    condition     = alltrue([for repo in var.repositories : repo.keep_last >= 3])
    error_message = "keep_last must be at least 3 so the deployed image and a rollback survive."
  }
}

variable "release_tag_pattern" {
  description = "Tags that count as releases. ci.yml must tag images as sha-<git sha>."
  type        = string
  default     = "sha-*"
}

variable "untagged_expiry_days" {
  description = "Days before orphaned untagged manifests are removed."
  type        = number
  default     = 7
}
