variable "name" {
  description = "Prefix for resource names, e.g. traffic-mlops."
  type        = string
}

variable "vpc_cidr" {
  description = "VPC address range. Must not overlap the k3s pod (10.42/16) or service (10.43/16) ranges."
  type        = string

  # DECISION: fail at plan time. An overlap applies cleanly in AWS and only shows
  # up later as pods that can't reach some nodes, which is painful to debug.
  validation {
    condition     = !startswith(var.vpc_cidr, "10.42.") && !startswith(var.vpc_cidr, "10.43.")
    error_message = "10.42.0.0/16 and 10.43.0.0/16 are the k3s default pod and service ranges."
  }
}

variable "public_subnets" {
  description = "Availability zone => subnet CIDR."
  type        = map(string)
}

variable "node_ports" {
  description = "Ports that cluster nodes may open to each other (never to the internet)."
  type = map(object({
    protocol = string
    port     = number
  }))
  default = {
    k3s_api       = { protocol = "tcp", port = 6443 }  # agents join and talk to the server
    flannel_vxlan = { protocol = "udp", port = 8472 }  # pod-to-pod traffic between nodes
    kubelet       = { protocol = "tcp", port = 10250 } # metrics-server scrapes
  }
}
