# Level 3 · Aware
# Bucket, region and locking come from ../../backend.hcl (gitignored).
terraform {
  backend "s3" {
    key = "prod/terraform.tfstate"
  }
}
