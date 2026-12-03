environment                = "prod"
location                   = "eastus2"
network_default_action     = "Deny"
acr_sku                    = "Standard"
storage_replication_type   = "GRS"
log_retention_days         = 90
key_vault_purge_protection = true
cpu                        = 2.0
memory                     = "4Gi"
min_replicas               = 2
max_replicas               = 6
ingress_external           = true
# allowed_ip_ranges must include the CI runner egress IP (or use a self-hosted runner) so Terraform can reach Key Vault and storage.
# alert_emails = ["oncall@example.com"]
