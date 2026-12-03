data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 5
  upper   = false
  special = false
}

resource "random_password" "api_key" {
  length  = 40
  special = false
}

locals {
  name_prefix = "${var.project}-${var.environment}"
  flat_prefix = "${var.project}${var.environment}"
  suffix      = random_string.suffix.result

  tags = merge(var.tags, {
    project     = var.project
    environment = var.environment
    managed_by  = "terraform"
  })
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.name_prefix}"
  location = var.location
  tags     = local.tags
}

module "networking" {
  source              = "./modules/networking"
  name_prefix         = local.name_prefix
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

module "monitoring" {
  source              = "./modules/monitoring"
  name_prefix         = local.name_prefix
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  retention_in_days   = var.log_retention_days
  tags                = local.tags
}

module "storage" {
  source                 = "./modules/storage"
  name                   = "st${local.flat_prefix}${local.suffix}"
  location               = var.location
  resource_group_name    = azurerm_resource_group.this.name
  replication_type       = var.storage_replication_type
  network_default_action = var.network_default_action
  allowed_subnet_ids     = [module.networking.container_apps_subnet_id]
  allowed_ip_ranges      = var.allowed_ip_ranges
  tags                   = local.tags
}

module "acr" {
  source              = "./modules/acr"
  name                = "acr${local.flat_prefix}${local.suffix}"
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  sku                 = var.acr_sku
  tags                = local.tags
}

module "keyvault" {
  source                   = "./modules/keyvault"
  name                     = "kv-${local.flat_prefix}-${local.suffix}"
  location                 = var.location
  resource_group_name      = azurerm_resource_group.this.name
  tenant_id                = data.azurerm_client_config.current.tenant_id
  admin_object_id          = data.azurerm_client_config.current.object_id
  purge_protection_enabled = var.key_vault_purge_protection
  network_default_action   = var.network_default_action
  allowed_subnet_ids       = [module.networking.container_apps_subnet_id]
  allowed_ip_ranges        = var.allowed_ip_ranges
  secrets = {
    "rag-api-key" = random_password.api_key.result
  }
  tags = local.tags
}

module "container_app" {
  source                     = "./modules/container_app"
  name_prefix                = local.name_prefix
  location                   = var.location
  resource_group_name        = azurerm_resource_group.this.name
  subnet_id                  = module.networking.container_apps_subnet_id
  log_analytics_workspace_id = module.monitoring.log_analytics_workspace_id
  acr_id                     = module.acr.id
  acr_login_server           = module.acr.login_server
  key_vault_id               = module.keyvault.id
  api_key_secret_id          = module.keyvault.secret_versionless_ids["rag-api-key"]
  storage_account_name       = module.storage.name
  storage_account_key        = module.storage.primary_access_key
  documents_share_name       = module.storage.documents_share_name
  traces_share_name          = module.storage.traces_share_name
  deploy_app                 = var.deploy_app
  container_image            = var.container_image
  cpu                        = var.cpu
  memory                     = var.memory
  min_replicas               = var.min_replicas
  max_replicas               = var.max_replicas
  ingress_external           = var.ingress_external
  allowed_ingress_cidrs      = var.allowed_ingress_cidrs
  tags                       = local.tags
}

module "alerts" {
  count  = var.deploy_app && length(var.alert_emails) > 0 ? 1 : 0
  source = "./modules/alerts"

  name_prefix         = local.name_prefix
  resource_group_name = azurerm_resource_group.this.name
  container_app_id    = module.container_app.app_id
  email_receivers     = var.alert_emails
  tags                = local.tags
}
