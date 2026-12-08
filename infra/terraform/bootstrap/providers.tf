# Level 3 · Aware
# AWS provider config for the bootstrap: region, account guard, default tags.

provider "aws" {
  region = var.region

  # DECISION: refuse to plan/apply against any other account. If AWS_PROFILE
  # points at the wrong account, Terraform errors before touching anything.
  # The ID comes from a gitignored *.auto.tfvars so it stays out of the public repo.
  allowed_account_ids = [var.allowed_account_id]

  # DECISION: no `profile = ...` here. Credentials come from the environment:
  # AWS_PROFILE (SSO) on the laptop, OIDC env vars in GitHub Actions.
  # A hardcoded profile would break CI.

  default_tags {
    tags = {
      Project   = var.project
      Stack     = "bootstrap"
      ManagedBy = "terraform"
    }
  }
}
