# Level 2 · Fluent
# Firewall for the nodes. Nodes have public IPs, so this file is what keeps the
# internet out. Visitors arrive through Cloudflare Tunnel, which dials outwards.

# Adopts the VPC's built-in default group and strips its rules, so an instance
# launched without an explicit group can't talk to anything.
resource "aws_default_security_group" "locked" {
  vpc_id = aws_vpc.this.id

  tags = { Name = "${var.name}-default-do-not-use" }
}

resource "aws_security_group" "nodes" {
  name        = "${var.name}-nodes"
  description = "k3s nodes: no inbound from the internet, only from each other"
  vpc_id      = aws_vpc.this.id

  tags = { Name = "${var.name}-nodes" }
}

# DECISION: the source is the group itself, not the VPC CIDR. Only instances that
# carry this group can reach the k3s ports, and node IPs can change freely (spot).
resource "aws_vpc_security_group_ingress_rule" "node_to_node" {
  for_each = var.node_ports

  security_group_id            = aws_security_group.nodes.id
  referenced_security_group_id = aws_security_group.nodes.id
  description                  = each.key
  ip_protocol                  = each.value.protocol
  from_port                    = each.value.port
  to_port                      = each.value.port
}

# DECISION: all egress allowed. Caltrans, Cloudflare and GitHub IPs change, and
# security groups can't filter by hostname. Per-namespace egress is enforced with
# NetworkPolicies in Week 6. Must be explicit: Terraform removes AWS's default rule.
resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.nodes.id
  description       = "all outbound"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}
