# Level 3 · Aware
provider "aws" {
  region              = var.region
  allowed_account_ids = [var.allowed_account_id] # refuse to run against the wrong account

  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "terraform"
      Stack     = "prod"
    }
  }
}
