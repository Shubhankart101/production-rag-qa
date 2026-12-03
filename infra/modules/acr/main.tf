resource "azurerm_container_registry" "this" {
  name                = var.name
  location            = var.location
  resource_group_name = var.resource_group_name
  sku                 = var.sku
  # Pulls use managed identity and pushes use OIDC-authenticated role assignments, never the admin account.
  admin_enabled = false
  tags          = var.tags
}
