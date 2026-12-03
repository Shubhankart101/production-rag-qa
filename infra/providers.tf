terraform {
  required_version = ">= 1.6"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.10"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.12"
    }
  }

  # Configured per environment: terraform init -backend-config=envs/<env>.backend.hcl
  backend "azurerm" {}
}

# Subscription comes from ARM_SUBSCRIPTION_ID; auth from OIDC (ARM_USE_OIDC) or az login.
provider "azurerm" {
  features {
    key_vault {
      purge_soft_delete_on_destroy = false
    }
  }
}
