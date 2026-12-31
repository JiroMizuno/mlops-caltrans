# Level 3 · Aware
output "launch_template_id" {
  description = "For aws_instance or an Auto Scaling group."
  value       = aws_launch_template.this.id
}

output "launch_template_version" {
  description = "Newest version. Changes whenever anything in the template changes."
  value       = aws_launch_template.this.latest_version
}
