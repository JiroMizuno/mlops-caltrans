# Level 2 · Fluent
# The control node: one on-demand server that runs the k3s control plane.

# --- 1. Pinned values --------------------------------------------------------

locals {
  # DECISION: pinned, not "latest". A lookup would find a new image every few weeks and
  # plan a rebuild of the cluster. Same image for both arm64 node types. To get the ID:
  #   aws ssm get-parameter --region ap-northeast-1 --query Parameter.Value --output text \
  #     --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64
  node_ami_id = "ami-0cd236a414f5215c0"

  # DECISION: one minor version behind the newest, because add-ons such as Kyverno and
  # ArgoCD take time to support a new Kubernetes release.
  k3s_version = "v1.36.8+k3s1"

  # Every agent joins through this address, so it must survive a rebuild.
  control_az         = "ap-northeast-1a"
  control_private_ip = "10.20.1.10"
}

# --- 2. The blueprint: free, starts nothing -----------------------------------

module "control_node" {
  source = "../../modules/k3s-node"

  name                  = "${var.project}-control"
  region                = var.region
  ami_id                = local.node_ami_id
  instance_type         = "t4g.medium"
  security_group_id     = module.vpc.node_security_group_id
  subnet_id             = module.vpc.public_subnet_ids[local.control_az]
  private_ip            = local.control_private_ip
  instance_profile_name = aws_iam_instance_profile.node["control"].name
  token_parameter       = local.agent_token_parameter

  k3s_role    = "server"
  k3s_version = local.k3s_version
  k3s_config = {
    node-ip            = local.control_private_ip
    node-label         = ["node-role=control"]
    secrets-encryption = true

    # DECISION: no ingress controller and no load balancer. Cloudflare Tunnel sends
    # traffic straight to Services, and this node has only 4 GB of RAM.
    disable = ["traefik", "servicelb"]
  }
}

# --- 3. The server: billing starts here --------------------------------------

resource "aws_instance" "control" {
  # DECISION: tracks the newest template version, so any change there replaces this node
  # and wipes the cluster. That's what we want while it's empty. Before Postgres moves
  # in, add ignore_changes = [launch_template] so a rebuild is always deliberate.
  launch_template {
    id      = module.control_node.launch_template_id
    version = module.control_node.launch_template_version
  }

  # DECISION: keep the T4g default, stated here because it can cost extra. In standard
  # mode a busy hour would throttle the API server, which looks like a broken cluster.
  credit_specification {
    cpu_credits = "unlimited"
  }

  tags = { Name = "${var.project}-control" }

  # Booting needs the role's permissions and a route to the internet. Terraform can't
  # see either dependency, because nothing above refers to them.
  depends_on = [aws_iam_role_policy.node_base, module.vpc]
}
