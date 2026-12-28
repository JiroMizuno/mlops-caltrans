# Level 2 · Fluent
module "vpc" {
  source = "../../modules/vpc"

  name     = var.project
  vpc_cidr = "10.20.0.0/16"

  # DECISION: three AZs although the cluster has 2-3 nodes. Subnets are free, and
  # each extra AZ is another pool the spot ASGs can find capacity in.
  public_subnets = {
    "ap-northeast-1a" = "10.20.1.0/24"
    "ap-northeast-1c" = "10.20.2.0/24"
    "ap-northeast-1d" = "10.20.3.0/24"
  }
}
