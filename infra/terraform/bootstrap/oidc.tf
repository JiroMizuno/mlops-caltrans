# Level 1 · Own it
# Lets GitHub Actions use AWS without any stored key. Each job gets a signed token from
# GitHub, and AWS swaps it for credentials that expire after an hour.
# Only the `ci` role exists for now: it can add images to ECR and nothing else. ADR-013.

# --- Config -------------------------------------------------------------------

variable "github_repo" {
  description = "The one repository AWS trusts. The IDs are public and never change or get reused."
  type = object({
    owner    = string
    owner_id = string
    name     = string
    id       = string
  })
  default = {
    owner    = "JiroMizuno"
    owner_id = "315339254"
    name     = "mlops-caltrans"
    id       = "1476422714"
  }

  validation {
    condition     = can(regex("^[0-9]+$", var.github_repo.owner_id)) && can(regex("^[0-9]+$", var.github_repo.id))
    error_message = "Set owner_id and id to the numeric GitHub IDs (curl https://api.github.com/repos/OWNER/NAME)."
  }
}

locals {
  github_issuer = "token.actions.githubusercontent.com"
  aws_audience  = "sts.amazonaws.com"
  main_ref      = "refs/heads/main"

  # DECISION: the subject holds names and IDs, because GitHub issues it that way for every
  # repo created after July 15, 2026. The older name-only form, still shown in most
  # tutorials, never matches this repo.
  main_branch_subject = join("", [
    "repo:${var.github_repo.owner}@${var.github_repo.owner_id}",
    "/${var.github_repo.name}@${var.github_repo.id}",
    ":ref:${local.main_ref}",
  ])

  # Path of a workflow file as GitHub writes it in the token. Names only, no IDs.
  workflow_dir = "${var.github_repo.owner}/${var.github_repo.name}/.github/workflows"
}

# --- Trust: AWS accepts tokens signed by GitHub -------------------------------

# One per AWS account. On its own it gives nobody access: a role has to trust it first.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://${local.github_issuer}"
  client_id_list = [local.aws_audience]
}

# --- Role `ci`: who may use it ------------------------------------------------

data "aws_iam_policy_document" "ci_trust" {
  statement {
    sid     = "CiWorkflowOnMain"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    # The token was made for AWS, not for another service that also accepts GitHub tokens.
    condition {
      test     = "StringEquals"
      variable = "${local.github_issuer}:aud"
      values   = [local.aws_audience]
    }

    # DECISION: exact match on this repo's main branch, no wildcard. A pull request has a
    # different subject, so its code can never push an image.
    condition {
      test     = "StringEquals"
      variable = "${local.github_issuer}:sub"
      values   = [local.main_branch_subject]
    }

    # DECISION: also pin the workflow file. promote.yml and janitor.yml will run on main
    # too, with the same subject, so without this they could use the ci role as well.
    condition {
      test     = "StringEquals"
      variable = "${local.github_issuer}:job_workflow_ref"
      values   = ["${local.workflow_dir}/ci.yml@${local.main_ref}"]
    }
  }
}

resource "aws_iam_role" "ci" {
  name               = "${var.project}-ci"
  description        = "GitHub Actions ci.yml on main: push images to ECR"
  assume_role_policy = data.aws_iam_policy_document.ci_trust.json
}

# --- Role `ci`: what it may do ------------------------------------------------

data "aws_iam_policy_document" "ci_push" {
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"] # account-wide action; it can't be limited to a repository
  }

  # AWS's own minimal list for pushing. There is no delete, and tags are immutable, so CI
  # can add images but can't change or remove one that already exists.
  statement {
    sid = "PushImages"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    # DECISION: the ARN is built from the name prefix. The repos belong to envs/prod, and
    # bootstrap must not depend on a stack that is created after it.
    resources = ["arn:aws:ecr:${var.region}:${var.allowed_account_id}:repository/${var.project}/*"]
  }
}

resource "aws_iam_role_policy" "ci_push" {
  name   = "push-images"
  role   = aws_iam_role.ci.name
  policy = data.aws_iam_policy_document.ci_push.json
}
