variable "name" {
  description = "Bucket name prefix, e.g. traffic-mlops => traffic-mlops-frames-<random>."
  type        = string
}

variable "buckets" {
  description = "Short name => settings. Leave expire_after_days out to keep objects forever."
  type = map(object({
    versioned         = bool
    expire_after_days = optional(number)
  }))
}

variable "old_version_retention_days" {
  description = "Days an overwritten or deleted object stays recoverable in a versioned bucket."
  type        = number
  default     = 30
}

variable "incomplete_upload_cleanup_days" {
  description = "Days before the parts of an unfinished multipart upload are removed."
  type        = number
  default     = 7
}
