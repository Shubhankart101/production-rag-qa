resource "azurerm_storage_account" "this" {
  name                            = var.name
  location                        = var.location
  resource_group_name             = var.resource_group_name
  account_tier                    = "Standard"
  account_replication_type        = var.replication_type
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  # Container Apps mounts Azure Files with an account key, so key auth must stay on.
  shared_access_key_enabled = true
  tags                      = var.tags

  blob_properties {
    delete_retention_policy {
      days = 7
    }
  }

  share_properties {
    retention_policy {
      days = 7
    }
  }

  network_rules {
    default_action             = var.network_default_action
    bypass                     = ["AzureServices"]
    virtual_network_subnet_ids = var.allowed_subnet_ids
    ip_rules                   = var.allowed_ip_ranges
  }
}

# Source documents are mounted read-only; traces are written by the app.
resource "azurerm_storage_share" "documents" {
  name               = "documents"
  storage_account_id = azurerm_storage_account.this.id
  quota              = var.documents_share_quota_gb
}

resource "azurerm_storage_share" "traces" {
  name               = "traces"
  storage_account_id = azurerm_storage_account.this.id
  quota              = 5
}
