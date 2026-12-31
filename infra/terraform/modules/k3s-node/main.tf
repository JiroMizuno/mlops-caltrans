# Level 2 · Fluent
# The blueprint of a k3s node: machine, firewall, role, disk and first-boot script.
# Starts nothing by itself. control.tf launches one server from it; the inference
# ASG will launch agents from a second copy.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

# --- 1. Render the boot file ------------------------------------------------

locals {
  token_file = "/etc/rancher/k3s/join-token"

  # Same secret, two flags: a server says which token agents must present, and an
  # agent presents it.
  token_flag = var.k3s_role == "server" ? "agent-token-file" : "token-file"

  user_data = templatefile("${path.module}/cloud-init.yaml.tftpl", {
    region          = var.region
    k3s_role        = var.k3s_role
    k3s_version     = var.k3s_version
    k3s_config      = yamlencode(merge(var.k3s_config, { (local.token_flag) = local.token_file }))
    token_file      = local.token_file
    token_parameter = var.token_parameter
  })
}

# --- 2. The machine ----------------------------------------------------------

resource "aws_launch_template" "this" {
  name          = var.name
  image_id      = var.ami_id
  instance_type = var.instance_type
  user_data     = base64encode(local.user_data)

  # DECISION: all network settings live in this one block. EC2 refuses a launch that
  # sets the firewall on the instance and the IP address on a network interface. An
  # Auto Scaling group leaves subnet_id and private_ip empty and picks its own.
  network_interfaces {
    security_groups       = [var.security_group_id]
    subnet_id             = var.subnet_id
    private_ip_address    = var.private_ip
    delete_on_termination = true # or a leftover interface would hold the fixed IP
  }

  iam_instance_profile {
    name = var.instance_profile_name
  }

  # --- 3. How pods reach the node's AWS role ---
  # DECISION: IMDSv2 only, because v1 hands the node's credentials to anyone who can
  # make a pod fetch a URL. Hop limit 2, because a pod is one network hop further away
  # than the node; with 1, ordinary pods could not use the node's role.
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  # --- 4. Disk ---
  block_device_mappings {
    device_name = "/dev/xvda" # root device on Amazon Linux 2023

    ebs {
      volume_type           = "gp3"
      volume_size           = var.root_volume_gb
      encrypted             = true
      delete_on_termination = true
    }
  }
}
