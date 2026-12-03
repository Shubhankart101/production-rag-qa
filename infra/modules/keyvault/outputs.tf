output "id" {
  value = azurerm_key_vault.this.id
}

output "vault_uri" {
  value = azurerm_key_vault.this.vault_uri
}

# Versionless IDs let Container Apps pick up rotated secret versions automatically.
output "secret_versionless_ids" {
  value = { for name, secret in azurerm_key_vault_secret.this : name => secret.versionless_id }
}
