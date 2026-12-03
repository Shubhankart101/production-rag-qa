variable "name_prefix" {
  type = string
}

variable "resource_group_name" {
  type = string
}

variable "container_app_id" {
  type = string
}

variable "email_receivers" {
  description = "Email addresses notified when an alert fires."
  type        = list(string)

  validation {
    condition     = length(var.email_receivers) > 0
    error_message = "At least one alert recipient is required."
  }
}

variable "error_5xx_threshold" {
  description = "5xx responses within the evaluation window that trigger an alert."
  type        = number
  default     = 10
}

variable "restart_threshold" {
  type    = number
  default = 3
}

variable "tags" {
  type    = map(string)
  default = {}
}
