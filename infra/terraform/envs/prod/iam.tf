# Level 1 · Own it
# What each k3s node may do in AWS: one role and one instance profile per node role.
# Nothing here starts a server. The control node and the inference ASG attach these.

locals {
  # Node role => the images its pods run. A new node role starts with a line here.
  nodes = {
    control   = { images = ["web"] }
    inference = { images = ["inference", "harvester"] }
  }

  # DECISION: only the agent token is shared through SSM. The server token gives full
  # control of the cluster, so it never leaves the control node. The value is put in
  # by hand, because anything Terraform creates can be read in the state file.
  agent_token_parameter = "/${var.project}/k3s/agent-token"

  # Cloudflare tunnel token
  tunnel_token_parameter = "/${var.project}/cloudflared/tunnel-token"
}

# --- Identity: who may use the role, and how EC2 receives it ----------------

data "aws_iam_policy_document" "ec2_trust" {
  statement {
    sid     = "Ec2Only"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "node" {
  for_each = local.nodes

  name               = "${var.project}-${each.key}"
  description        = "k3s ${each.key} node"
  assume_role_policy = data.aws_iam_policy_document.ec2_trust.json
}

# EC2 can't take a role directly. An instance profile is the wrapper it accepts.
resource "aws_iam_instance_profile" "node" {
  for_each = aws_iam_role.node

  name = each.value.name
  role = each.value.name
}

# --- Every node: SSM shell, join token, its own images ----------------------

data "aws_iam_policy_document" "node_base" {
  for_each = local.nodes

  # DECISION: not the AWS-managed AmazonSSMManagedInstanceCore. That policy also allows
  # ssm:GetParameter on "*", so any pod that reaches the node's credentials could read
  # every secret in Parameter Store. These five actions are all Session Manager needs.
  statement {
    sid = "SessionManager"
    actions = [
      "ssm:UpdateInstanceInformation",
      "ssmmessages:CreateControlChannel",
      "ssmmessages:CreateDataChannel",
      "ssmmessages:OpenControlChannel",
      "ssmmessages:OpenDataChannel",
    ]
    resources = ["*"] # AWS's own minimal policy uses "*" here too
  }

  # No kms:Decrypt needed: the default aws/ssm key lets every role in the account
  # decrypt through SSM. That makes this one ARN the only thing guarding the token.
  statement {
    sid       = "ReadJoinToken"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.region}:${var.allowed_account_id}:parameter${local.agent_token_parameter}"]
  }

  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"] # account-wide action; it can't be limited to a repository
  }

  # The login above opens nothing by itself. This decides which images it can pull.
  statement {
    sid       = "PullOwnImages"
    actions   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = [for image in each.value.images : module.ecr.repository_arns[image]]
  }
}

# DECISION: inline policies, not standalone ones. Each belongs to exactly one role, is
# deleted with it, and can't be attached to something else by accident.
resource "aws_iam_role_policy" "node_base" {
  for_each = local.nodes

  name   = "node-base"
  role   = aws_iam_role.node[each.key].name
  policy = data.aws_iam_policy_document.node_base[each.key].json
}

# --- Inference node only: read models, write frames -------------------------

data "aws_iam_policy_document" "inference_data" {
  # No s3:ListBucket: the worker gets the exact key from model-version.yaml. The cost
  # is that a wrong key returns 403 (Access Denied) instead of 404.
  statement {
    sid       = "ReadModels"
    actions   = ["s3:GetObject"]
    resources = ["${module.s3.bucket_arns["artifacts"]}/models/*"]
  }

  # Write-only, same scope as the laptop's FramesWriter permission set.
  statement {
    sid       = "WriteHarvestedFrames"
    actions   = ["s3:PutObject"]
    resources = ["${module.s3.bucket_arns["frames"]}/baseline/*"]
  }
}

resource "aws_iam_role_policy" "inference_data" {
  name   = "inference-data"
  role   = aws_iam_role.node["inference"].name
  policy = data.aws_iam_policy_document.inference_data.json
}

# --- Control node only: the Cloudflare tunnel token -------------------------

data "aws_iam_policy_document" "control_secrets" {
  # DECISION: one exact name, no "/traffic-mlops/*". Any pod on this node can use the
  # node's role, so every parameter listed here is readable by all of them.
  statement {
    sid       = "ReadTunnelToken"
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.region}:${var.allowed_account_id}:parameter${local.tunnel_token_parameter}"]
  }
}

resource "aws_iam_role_policy" "control_secrets" {
  name   = "control-secrets"
  role   = aws_iam_role.node["control"].name
  policy = data.aws_iam_policy_document.control_secrets.json
}