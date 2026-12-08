variable "region" {
  description = "Infomaniak Public Cloud region (both in Switzerland). Check OS_REGION_NAME in the OpenRC file from the Manager."
  type        = string
  default     = "dc3-a"
}

variable "name" {
  description = "Prefix of every resource name."
  type        = string
  default     = "peritus"
}

variable "flavor" {
  description = "Instance size. a2-ram4-disk20-perf1 = 2 vCPU, 4 GB RAM, 20 GB disk. Stay at 8 GB RAM or less: larger flavors cost about three times more from 2027."
  type        = string
  default     = "a2-ram4-disk20-perf1"
}

variable "image" {
  description = "Debian image name, as listed by `openstack image list`."
  type        = string
  default     = "Debian 13 trixie"
}

variable "network" {
  description = "Public network: each instance gets a public IPv4 and IPv6."
  type        = string
  default     = "ext-net1"
}

variable "deploy_ssh_public_key" {
  description = "Public half of the deploy key, for the `deploy` user (Docker, no sudo). The private half goes to the GitHub secret DEPLOY_SSH_KEY."
  type        = string
}

variable "admin_ssh_public_key" {
  description = "Public half of the administrator's own key, for the `debian` user (sudo)."
  type        = string
}

variable "ssh_allowed_cidrs" {
  description = "Addresses allowed to reach SSH (port 22). GitHub Actions runners use changing addresses, so the default is open; the server only accepts keys and fail2ban bans abusers."
  type        = list(string)
  default     = ["0.0.0.0/0", "::/0"]
}
