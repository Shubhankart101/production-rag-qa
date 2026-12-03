output "environment_id" {
  value = azurerm_container_app_environment.this.id
}

output "identity_principal_id" {
  value = azurerm_user_assigned_identity.app.principal_id
}

output "app_id" {
  value = try(azurerm_container_app.this[0].id, null)
}

output "app_name" {
  value = try(azurerm_container_app.this[0].name, null)
}

output "app_fqdn" {
  value = try(azurerm_container_app.this[0].ingress[0].fqdn, null)
}
