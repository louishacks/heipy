terraform {
  required_version = ">= 1.8.0"
  required_providers {
    openstack = {
      source  = "terraform-provider-openstack/openstack"
      version = "~> 3.0"
    }
  }
}

# Credentials come from the environment (an application credential limited to the
# Peritus project, see docs/deploy-infomaniak.md), never from this directory:
#   OS_AUTH_TYPE=v3applicationcredential
#   OS_AUTH_URL=https://api.pub1.infomaniak.cloud/identity/v3
#   OS_APPLICATION_CREDENTIAL_ID=...  OS_APPLICATION_CREDENTIAL_SECRET=...
provider "openstack" {
  region = var.region
}
