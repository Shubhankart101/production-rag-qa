variable "name_prefix" {
  description = "Prefix applied to resource names, for example rag-dev."
  type        = string
}

variable "location" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "address_space" {
  description = "CIDR blocks for the virtual network."
  type        = list(string)
  default     = ["10.20.0.0/16"]

  validation {
    condition     = length(var.address_space) > 0
    error_message = "At least one address space is required."
  }
}

variable "container_apps_subnet_prefix" {
  description = "Subnet for the Container Apps environment. Consumption environments need at least a /23."
  type        = string
  default     = "10.20.0.0/23"

  validation {
    condition     = tonumber(split("/", var.container_apps_subnet_prefix)[1]) <= 23
    error_message = "The Container Apps subnet must be /23 or larger."
  }
}

variable "tags" {
  type    = map(string)
  default = {}
}
