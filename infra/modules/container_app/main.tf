resource "azurerm_user_assigned_identity" "app" {
  name                = "${var.name_prefix}-id"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags
}

resource "azurerm_role_assignment" "acr_pull" {
  scope                = var.acr_id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

resource "azurerm_role_assignment" "key_vault_secrets_user" {
  scope                = var.key_vault_id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

resource "azurerm_container_app_environment" "this" {
  name                           = "${var.name_prefix}-cae"
  location                       = var.location
  resource_group_name            = var.resource_group_name
  log_analytics_workspace_id     = var.log_analytics_workspace_id
  infrastructure_subnet_id       = var.subnet_id
  internal_load_balancer_enabled = !var.ingress_external
  tags                           = var.tags
}

resource "azurerm_container_app_environment_storage" "documents" {
  name                         = "documents"
  container_app_environment_id = azurerm_container_app_environment.this.id
  account_name                 = var.storage_account_name
  share_name                   = var.documents_share_name
  access_key                   = var.storage_account_key
  access_mode                  = "ReadOnly"
}

resource "azurerm_container_app_environment_storage" "traces" {
  name                         = "traces"
  container_app_environment_id = azurerm_container_app_environment.this.id
  account_name                 = var.storage_account_name
  share_name                   = var.traces_share_name
  access_key                   = var.storage_account_key
  access_mode                  = "ReadWrite"
}

resource "azurerm_container_app" "this" {
  count = var.deploy_app ? 1 : 0

  name                         = "${var.name_prefix}-api"
  container_app_environment_id = azurerm_container_app_environment.this.id
  resource_group_name          = var.resource_group_name
  revision_mode                = "Single"
  tags                         = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.app.id]
  }

  registry {
    server   = var.acr_login_server
    identity = azurerm_user_assigned_identity.app.id
  }

  secret {
    name                = "api-key"
    key_vault_secret_id = var.api_key_secret_id
    identity            = azurerm_user_assigned_identity.app.id
  }

  ingress {
    external_enabled           = var.ingress_external
    target_port                = 8000
    transport                  = "http"
    allow_insecure_connections = false

    dynamic "ip_security_restriction" {
      for_each = var.allowed_ingress_cidrs
      content {
        name             = "allow-${replace(replace(ip_security_restriction.value, "/", "-"), ".", "-")}"
        action           = "Allow"
        ip_address_range = ip_security_restriction.value
      }
    }

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    min_replicas = var.min_replicas
    max_replicas = var.max_replicas

    http_scale_rule {
      name                = "http-concurrency"
      concurrent_requests = var.concurrent_requests_per_replica
    }

    volume {
      name         = "documents"
      storage_name = azurerm_container_app_environment_storage.documents.name
      storage_type = "AzureFile"
    }

    volume {
      name         = "traces"
      storage_name = azurerm_container_app_environment_storage.traces.name
      storage_type = "AzureFile"
    }

    container {
      name   = "api"
      image  = var.container_image
      cpu    = var.cpu
      memory = var.memory

      env {
        name  = "RAG_DOCS_DIR"
        value = "/mnt/data/documents"
      }

      env {
        name  = "RAG_TRACES_DIR"
        value = "/mnt/data/traces"
      }

      env {
        name  = "ENABLE_TRACE_ENDPOINT"
        value = "false"
      }

      env {
        name        = "API_KEY"
        secret_name = "api-key"
      }

      volume_mounts {
        name = "documents"
        path = "/mnt/data/documents"
      }

      volume_mounts {
        name = "traces"
        path = "/mnt/data/traces"
      }

      startup_probe {
        transport               = "HTTP"
        port                    = 8000
        path                    = "/healthz"
        interval_seconds        = 5
        failure_count_threshold = 30
      }

      liveness_probe {
        transport               = "HTTP"
        port                    = 8000
        path                    = "/healthz"
        interval_seconds        = 30
        failure_count_threshold = 3
      }

      # /readyz builds the index on first call, so allow a generous timeout.
      readiness_probe {
        transport               = "HTTP"
        port                    = 8000
        path                    = "/readyz"
        interval_seconds        = 10
        timeout                 = 60
        failure_count_threshold = 10
      }
    }
  }

  lifecycle {
    # The app pipeline rolls new images with `az containerapp update`; Terraform must not revert them.
    ignore_changes = [template[0].container[0].image]

    precondition {
      condition     = var.container_image != ""
      error_message = "container_image must be set when deploy_app is true."
    }
  }

  depends_on = [
    azurerm_role_assignment.acr_pull,
    azurerm_role_assignment.key_vault_secrets_user,
  ]
}
