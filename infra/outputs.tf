output "resource_group_name" {
  value = azurerm_resource_group.this.name
}

output "acr_name" {
  value = module.acr.name
}

output "acr_login_server" {
  value = module.acr.login_server
}

output "storage_account_name" {
  value = module.storage.name
}

output "documents_share_name" {
  value = module.storage.documents_share_name
}

output "key_vault_secret_ids" {
  value = module.keyvault.secret_versionless_ids
}

output "container_app_name" {
  value = module.container_app.app_name
}

output "app_url" {
  value = module.container_app.app_fqdn == null ? null : "https://${module.container_app.app_fqdn}"
}
