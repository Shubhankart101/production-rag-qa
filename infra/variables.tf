variable "environment" {
  type = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "environment must be dev or prod."
  }
}

variable "project" {
  type    = string
  default = "ragqa"

  validation {
    condition     = can(regex("^[a-z0-9]{3,10}$", var.project))
    error_message = "project must be 3-10 lowercase alphanumerics."
  }
}

variable "location" {
  type    = string
  default = "eastus2"
}

variable "network_default_action" {
  description = "Default action for storage and Key Vault firewalls (Allow or Deny)."
  type        = string
  default     = "Allow"
}

variable "allowed_ip_ranges" {
  description = "Public IPs/CIDRs allowed through storage and Key Vault firewalls (for example the CI runner)."
  type        = list(string)
  default     = []
}

variable "acr_sku" {
  type    = string
  default = "Basic"
}

variable "storage_replication_type" {
  type    = string
  default = "LRS"
}

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "key_vault_purge_protection" {
  type    = bool
  default = false
}

variable "deploy_app" {
  description = "Create the container app. Apply once with false, push an image, then apply with true."
  type        = bool
  default     = false
}

variable "container_image" {
  type    = string
  default = ""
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
}

variable "max_replicas" {
  type    = number
  default = 3
}

variable "ingress_external" {
  type    = bool
  default = true
}

variable "allowed_ingress_cidrs" {
  type    = list(string)
  default = []
}

variable "alert_emails" {
  type    = list(string)
  default = []
}

variable "tags" {
  type    = map(string)
  default = {}
}
