# The AKS cluster for demos. It costs money only while it exists, so it can be switched off
# with "-var cluster=false". The rest is free and stays. See README.md.

terraform {
  required_version = ">= 1.8"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
  }
}

# The subscription comes from ARM_SUBSCRIPTION_ID, so it is not in this public repository.
provider "azurerm" {
  features {}
  # Registered once by hand. Terraform would otherwise register many that are not needed.
  resource_provider_registrations = "none"
}

variable "cluster" {
  description = "Whether the cluster exists"
  type        = bool
  default     = true
}

resource "azurerm_resource_group" "main" {
  name     = "rg-o2-stores"
  location = "swedencentral" # allows this node size on a free trial
  tags     = { project = "o2-stores" }
}

resource "azurerm_kubernetes_cluster" "main" {
  count = var.cluster ? 1 : 0

  name                = "o2-stores"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = azurerm_resource_group.main.tags
  dns_prefix          = "o2-stores"
  kubernetes_version  = "1.36"
  sku_tier            = "Free" # the control plane costs nothing

  identity {
    type = "SystemAssigned"
  }

  default_node_pool {
    name            = "system"
    vm_size         = "Standard_D2as_v5"
    node_count      = 2 # 4 vCPUs in total, all that a free trial allows
    os_disk_size_gb = 32

    # Azure's default. Without it here, Terraform wants to change it on every run.
    upgrade_settings {
      max_surge = "10%"
    }
  }

  # Node updates need a third node for a moment, and there is no quota for one. The cluster
  # lives for hours, so a new one is the update.
  node_os_upgrade_channel = "None"

  node_provisioning_profile {
    mode = "Manual" # always these two nodes
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay"
  }
}

output "connect" {
  description = "Adds the cluster to kubectl"
  value       = var.cluster ? "az aks get-credentials --resource-group rg-o2-stores --name o2-stores" : "no cluster"
}
