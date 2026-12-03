variable "name_prefix" {
  type = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "subnet_id" {
  description = "Subnet used for the Container Apps environment."
  type        = string
}

variable "log_analytics_workspace_id" {
  type = string
}

variable "acr_id" {
  type = string
}

variable "acr_login_server" {
  type = string
}

variable "key_vault_id" {
  type = string
}

variable "api_key_secret_id" {
  description = "Versionless Key Vault secret ID holding the API key."
  type        = string
}

variable "storage_account_name" {
  type = string
}

variable "storage_account_key" {
  type      = string
  sensitive = true
}

variable "documents_share_name" {
  type = string
}

variable "traces_share_name" {
  type = string
}

variable "deploy_app" {
  description = "Create the container app. Keep false on first apply until an image exists in the registry."
  type        = bool
  default     = true
}

variable "container_image" {
  description = "Full image reference. Only used at creation; later rollouts are managed by the app pipeline."
  type        = string
  default     = ""

  validation {
    condition     = var.container_image == "" || can(regex("^[^\\s]+:[^\\s]+$", var.container_image))
    error_message = "container_image must be an image reference with an explicit tag, for example myacr.azurecr.io/rag-qa:abc123."
  }
}

variable "cpu" {
  type    = number
  default = 1.0
}

variable "memory" {
  type    = string
  default = "2Gi"
}

variable "min_replicas" {
  type    = number
  default = 1

  validation {
    condition     = var.min_replicas >= 0
    error_message = "min_replicas cannot be negative."
  }
}

variable "max_replicas" {
  type    = number
  default = 3

  validation {
    condition     = var.max_replicas >= 1
    error_message = "max_replicas must be at least 1."
  }
}

variable "concurrent_requests_per_replica" {
  type    = number
  default = 20
}

variable "ingress_external" {
  description = "Expose the app on a public endpoint. When false the environment uses an internal load balancer."
  type        = bool
  default     = true
}

variable "allowed_ingress_cidrs" {
  description = "Optional CIDR allow-list for ingress. Empty means no restriction."
  type        = list(string)
  default     = []
}

variable "tags" {
  type    = map(string)
  default = {}
}
