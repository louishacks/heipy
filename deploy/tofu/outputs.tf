output "ipv4" {
  description = "Point the domain's A record here."
  value       = openstack_compute_instance_v2.prod.access_ip_v4
}

output "ipv6" {
  description = "Point the domain's AAAA record here."
  value       = openstack_compute_instance_v2.prod.access_ip_v6
}
