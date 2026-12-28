# Level 2 · Fluent
# One private, immutable image repository per service, with automatic cleanup.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

resource "aws_ecr_repository" "this" {
  for_each = var.repositories

  name = "${var.namespace}/${each.key}"

  # DECISION: immutable tags. The image that was scanned and signed under a tag is
  # the image that runs; nobody can push different content to the same tag later.
  image_tag_mutability = "IMMUTABLE"

  # DECISION: AES256, not a customer-managed KMS key. With one admin account a key
  # adds cost and a key policy to maintain, but no real access boundary.
  encryption_configuration {
    encryption_type = "AES256"
  }

  # Second opinion only. Trivy in ci.yml is the gate that blocks a bad image.
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each = var.repositories

  repository = aws_ecr_repository.this[each.key].name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep the last ${each.value.keep_last} releases"
        selection = {
          tagStatus      = "tagged"
          tagPatternList = [var.release_tag_pattern]
          countType      = "imageCountMoreThan"
          countNumber    = each.value.keep_last
        }
        action = { type = "expire" }
      },
      {
        # DECISION: needed for multi-arch. Expiring a release removes only its index;
        # the arm64/amd64 images it pointed to are untagged and hold the actual GBs.
        # ECR won't expire them while an index still references them.
        rulePriority = 2
        description  = "Remove orphaned untagged images"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = var.untagged_expiry_days
        }
        action = { type = "expire" }
      },
    ]
  })
}
