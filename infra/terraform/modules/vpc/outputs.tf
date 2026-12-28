output "vpc_id" {
  description = "VPC ID."
  value       = aws_vpc.this.id
}

output "public_subnet_ids" {
  description = "Availability zone => subnet ID. The control node picks one; the ASGs use all."
  value       = { for az, subnet in aws_subnet.public : az => subnet.id }
}

output "node_security_group_id" {
  description = "Attach to every k3s node."
  value       = aws_security_group.nodes.id
}
