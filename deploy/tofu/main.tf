# One production instance for Heipy on the Infomaniak Public Cloud.
# Creates: a key pair, a security group (HTTP, HTTPS, SSH, ICMP) and the instance with
# cloud-init (Docker, automatic security updates, encrypted nightly backups).
# Cost at 2027 prices: about CHF 9.38/month for a2-ram4-disk20-perf1 + its public IPv4.

# The administrator's own key, for the `debian` user (sudo). The deploy key goes to the `deploy` user.
resource "openstack_compute_keypair_v2" "admin" {
  name       = "${var.name}-admin"
  public_key = trimspace(var.admin_ssh_public_key)
}

resource "openstack_networking_secgroup_v2" "web" {
  name        = "${var.name}-web"
  description = "Heipy: HTTP/HTTPS from anywhere, SSH from allowed addresses"
}

locals {
  web_rules = {
    http4  = { port = 80, proto = "tcp", ether = "IPv4", cidr = "0.0.0.0/0" }
    http6  = { port = 80, proto = "tcp", ether = "IPv6", cidr = "::/0" }
    https4 = { port = 443, proto = "tcp", ether = "IPv4", cidr = "0.0.0.0/0" }
    https6 = { port = 443, proto = "tcp", ether = "IPv6", cidr = "::/0" }
    quic4  = { port = 443, proto = "udp", ether = "IPv4", cidr = "0.0.0.0/0" }
    quic6  = { port = 443, proto = "udp", ether = "IPv6", cidr = "::/0" }
  }
  ssh_rules = { for cidr in var.ssh_allowed_cidrs : cidr => strcontains(cidr, ":") ? "IPv6" : "IPv4" }
}

resource "openstack_networking_secgroup_rule_v2" "web" {
  for_each          = local.web_rules
  security_group_id = openstack_networking_secgroup_v2.web.id
  direction         = "ingress"
  ethertype         = each.value.ether
  protocol          = each.value.proto
  port_range_min    = each.value.port
  port_range_max    = each.value.port
  remote_ip_prefix  = each.value.cidr
}

resource "openstack_networking_secgroup_rule_v2" "ssh" {
  for_each          = local.ssh_rules
  security_group_id = openstack_networking_secgroup_v2.web.id
  direction         = "ingress"
  ethertype         = each.value
  protocol          = "tcp"
  port_range_min    = 22
  port_range_max    = 22
  remote_ip_prefix  = each.key
}

resource "openstack_networking_secgroup_rule_v2" "icmp" {
  for_each          = { IPv4 = "icmp", IPv6 = "ipv6-icmp" }
  security_group_id = openstack_networking_secgroup_v2.web.id
  direction         = "ingress"
  ethertype         = each.key
  protocol          = each.value
}

resource "openstack_compute_instance_v2" "prod" {
  name            = "${var.name}-prod"
  flavor_name     = var.flavor
  image_name      = var.image
  key_pair        = openstack_compute_keypair_v2.admin.name
  security_groups = [openstack_networking_secgroup_v2.web.name]
  user_data = templatefile("${path.module}/../cloud-init.yaml", {
    bootstrap_b64         = filebase64("${path.module}/../bootstrap.sh")
    deploy_ssh_public_key = trimspace(var.deploy_ssh_public_key)
  })

  network {
    name = var.network
  }

  lifecycle {
    # A change of image or cloud-init must not silently rebuild the server.
    ignore_changes = [image_name, user_data]
  }
}
