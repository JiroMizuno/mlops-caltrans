# Level 3 · Aware
# Pins the Terraform CLI and provider versions for the bootstrap root module.

terraform {
  # DECISION: >= 1.10 because S3 native state locking (use_lockfile) needs it;
  # < 2.0 so a future major release can't change behaviour under us.
  required_version = ">= 1.10, < 2.0"

  required_providers {
    aws = {
      source = "hashicorp/aws"
      # DECISION: pin the major version. Majors rename/remove arguments;
      # .terraform.lock.hcl then pins the exact build + checksums.
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

}
