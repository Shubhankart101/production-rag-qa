variable "name" {
  description = "Globally unique storage account name (3-24 lowercase alphanumerics)."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]{3,24}$", var.name))
    error_message = "Storage account names must be 3-24 lowercase letters and digits."
  }
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "replication_type" {
  type    = string
  default = "LRS"

  validation {
    condition     = contains(["LRS", "ZRS", "GRS", "GZRS"], var.replication_type)
    error_message = "replication_type must be one of LRS, ZRS, GRS, GZRS."
  }
}

variable "network_default_action" {
  description = "Firewall default action. Use Deny in production."
  type        = string
  default     = "Deny"

  validation {
    condition     = contains(["Allow", "Deny"], var.network_default_action)
    error_message = "network_default_action must be Allow or Deny."
  }
}

variable "allowed_subnet_ids" {
  description = "Subnets allowed through the storage firewall."
  type        = list(string)
  default     = []
}

variable "allowed_ip_ranges" {
  description = "Public IPs or CIDRs allowed through the storage firewall."
  type        = list(string)
  default     = []
}

variable "documents_share_quota_gb" {
  type    = number
  default = 5
}

variable "tags" {
  type    = map(string)
  default = {}
}
