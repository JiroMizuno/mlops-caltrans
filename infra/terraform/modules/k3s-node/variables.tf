# Level 3 · Aware
# --- 1. The machine ----------------------------------------------------------

variable "name" {
  description = "Launch template name, e.g. traffic-mlops-control."
  type        = string
}

variable "region" {
  description = "Region of the SSM parameter that holds the join token."
  type        = string
}

variable "ami_id" {
  description = "Amazon Linux 2023 AMI. Its architecture must match instance_type."
  type        = string

  validation {
    condition     = can(regex("^ami-[0-9a-f]{17}$", var.ami_id))
    error_message = "Must be a real AMI ID: ami- followed by 17 hex characters."
  }
}

variable "instance_type" {
  description = "EC2 instance type."
  type        = string
}

variable "security_group_id" {
  description = "The shared node security group."
  type        = string
}

variable "subnet_id" {
  description = "Set for a single server. Leave out for an Auto Scaling group, which picks its own."
  type        = string
  default     = null
}

variable "private_ip" {
  description = "Fixed private IP inside subnet_id. Leave out for an Auto Scaling group."
  type        = string
  default     = null
}

variable "instance_profile_name" {
  description = "Instance profile for this node role (iam.tf)."
  type        = string
}

variable "root_volume_gb" {
  description = "Root disk size. Holds the OS, container images and, on the server, the cluster database."
  type        = number
  default     = 25
}

# --- 2. What k3s runs on it --------------------------------------------------

variable "k3s_role" {
  description = "server runs the control plane; agent joins one."
  type        = string

  validation {
    condition     = contains(["server", "agent"], var.k3s_role)
    error_message = "Must be server or agent."
  }
}

variable "k3s_version" {
  description = "Exact k3s release tag. Agents must not be newer than the server."
  type        = string
}

variable "k3s_config" {
  description = "Contents of /etc/rancher/k3s/config.yaml, without the token line. Keys are k3s flags without the dashes."
  type        = any
}

variable "token_parameter" {
  description = "Name of the SSM SecureString that holds the join token."
  type        = string
}
