# Level 3 · Aware
variable "project" {
  description = "Name prefix and Project tag."
  type        = string
  default     = "traffic-mlops"
}

variable "region" {
  description = "AWS region."
  type        = string
  default     = "ap-northeast-1"
}

variable "allowed_account_id" {
  description = "The only account this stack may touch. Set in account.auto.tfvars (gitignored)."
  type        = string

  validation {
    condition     = can(regex("^[0-9]{12}$", var.allowed_account_id))
    error_message = "Must be a 12-digit AWS account ID."
  }
}
