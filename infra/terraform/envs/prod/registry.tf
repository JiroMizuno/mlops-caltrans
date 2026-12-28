# Level 2 · Fluent
module "ecr" {
  source = "../../modules/ecr"

  namespace = var.project

  repositories = {
    inference = { keep_last = 10 }
    harvester = { keep_last = 10 }
    web       = { keep_last = 10 }
    pipeline  = { keep_last = 3 } # CUDA image, several GB each
  }
}
