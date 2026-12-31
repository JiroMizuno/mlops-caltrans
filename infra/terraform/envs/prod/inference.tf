# Level 1 · Own it
# The inference node: one spot server that joins the cluster by itself, and is replaced
# by itself when AWS takes it back. Nothing worth keeping may live on this node.

# --- 1. The blueprint: free, starts nothing -----------------------------------

module "inference_node" {
  source = "../../modules/k3s-node"

  name                  = "${var.project}-inference"
  region                = var.region
  ami_id                = local.node_ami_id
  instance_type         = "c7g.large" # ADR-002: the benchmarked type
  security_group_id     = module.vpc.node_security_group_id
  instance_profile_name = aws_iam_instance_profile.node["inference"].name
  token_parameter       = local.agent_token_parameter
  # No subnet_id or private_ip: the group below picks a zone for each launch.

  k3s_role    = "agent"
  k3s_version = local.k3s_version # same local as the server: agents must not be newer
  k3s_config = {
    server     = "https://${local.control_private_ip}:6443"
    node-label = ["node-role=inference"]

    # DECISION: a random suffix on the node name. The name comes from the private IP, and
    # AWS can give a replacement an IP that was used before. k3s would then refuse it,
    # because the name is already tied to the dead node's password.
    with-node-id = true
  }
}

# --- 2. The group: keeps one server running. Billing starts here -----------------

resource "aws_autoscaling_group" "inference" {
  name                = "${var.project}-inference"
  vpc_zone_identifier = values(module.vpc.public_subnet_ids) # three zones, three spot pools

  # DECISION: always one node, but room for two. AWS often warns before it takes a spot
  # server back, and the spare slot lets the new one start while the old one still runs.
  min_size         = 1
  desired_capacity = 1
  max_size         = 2

  capacity_rebalance = true # act on that early warning

  # DECISION: "EC2" only checks that the machine runs, not that k3s joined. A load
  # balancer check isn't available, because there is no load balancer.
  health_check_type = "EC2"

  mixed_instances_policy {
    instances_distribution {
      on_demand_base_capacity                  = 0
      on_demand_percentage_above_base_capacity = 0 # all spot
      # DECISION: cheapest among the zones with spare capacity. "lowest-price" ignores
      # capacity, so it gets interrupted more.
      spot_allocation_strategy = "price-capacity-optimized"
    }

    launch_template {
      launch_template_specification {
        launch_template_id = module.inference_node.launch_template_id
        # A number, not "$Latest", so Terraform sees each change and starts a refresh.
        version = module.inference_node.launch_template_version
      }
      # DECISION: two server types, not one. On Dec 31, no zone had a spare c7g.large for
      # several minutes, so there was no inference node. m7g.large has the same Graviton3
      # CPU and more memory, so the benchmark should still hold.
      override {
        instance_type = "c7g.large"
      }
      override {
        instance_type = "m7g.large"
      }
    }
  }

  # --- 3. Changing the blueprint replaces the running node ---
  # Without this block, a new k3s version would wait for the next spot interruption.
  instance_refresh {
    strategy = "Rolling"

    preferences {
      min_healthy_percentage = 100 # start the new node first
      max_healthy_percentage = 200
    }
  }

  # The provider's default_tags don't reach servers that a group launches.
  dynamic "tag" {
    for_each = {
      Name    = "${var.project}-inference"
      Project = var.project
    }

    content {
      key                 = tag.key
      value               = tag.value
      propagate_at_launch = true
    }
  }

  # Booting needs the role's permissions, a route to the internet and a server to join.
  # Terraform can't see these dependencies, because nothing above refers to them.
  depends_on = [
    aws_iam_role_policy.node_base,
    aws_iam_role_policy.inference_data,
    aws_instance.control,
    module.vpc,
  ]
}
