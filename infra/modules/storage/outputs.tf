output "id" {
  value = azurerm_storage_account.this.id
}

output "name" {
  value = azurerm_storage_account.this.name
}

output "primary_access_key" {
  value     = azurerm_storage_account.this.primary_access_key
  sensitive = true
}

output "documents_share_name" {
  value = azurerm_storage_share.documents.name
}

output "traces_share_name" {
  value = azurerm_storage_share.traces.name
}
