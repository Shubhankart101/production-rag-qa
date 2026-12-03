# Infrastructure (Terraform on Azure)

All code lives in [infra/](../infra). Terraform >= 1.6, `azurerm ~> 4.10`.

## Layout

```text
infra/
├── main.tf  variables.tf  outputs.tf  providers.tf   # root configuration
├── envs/
│   ├── dev.tfvars   dev.backend.hcl
│   └── prod.tfvars  prod.backend.hcl
├── bootstrap/                                        # one-off: remote state storage
└── modules/
    ├── networking/     vnet + Container Apps subnet (service endpoints)
    ├── monitoring/     Log Analytics workspace
    ├── storage/        storage account + `documents` and `traces` file shares
    ├── acr/            container registry (admin disabled)
    ├── keyvault/       RBAC vault + secrets
    ├── container_app/  identity, environment, share mounts, the app
    └── alerts/         action group + metric alerts
```

One root configuration is reused for every environment; `envs/<env>.tfvars` and `envs/<env>.backend.hcl` provide the differences, and each environment has its own state key.

## Module reference

| Module | Key inputs | Key outputs |
| --- | --- | --- |
| `networking` | `address_space`, `container_apps_subnet_prefix` (must be /23 or larger) | `vnet_id`, `container_apps_subnet_id` |
| `monitoring` | `retention_in_days` | `log_analytics_workspace_id` |
| `storage` | `replication_type`, `network_default_action`, `allowed_subnet_ids`, `allowed_ip_ranges`, `documents_share_quota_gb` | `name`, `primary_access_key` (sensitive), `documents_share_name`, `traces_share_name` |
| `acr` | `sku` | `id`, `name`, `login_server` |
| `keyvault` | `tenant_id`, `admin_object_id`, `purge_protection_enabled`, `network_default_action`, `secrets` (sensitive map) | `id`, `secret_versionless_ids` |
| `container_app` | image, `cpu`, `memory`, replicas, `ingress_external`, `allowed_ingress_cidrs`, `deploy_app` | `app_name`, `app_fqdn`, `app_id`, `identity_principal_id` |
| `alerts` | `container_app_id`, `email_receivers`, thresholds | `action_group_id` |

Modules do not configure providers and each pins its own provider versions.

## Root variables

| Variable | Default | Description |
| --- | --- | --- |
| `environment` | required | `dev` or `prod` (validated) |
| `project` | `ragqa` | 3-10 lowercase alphanumerics, used in names |
| `location` | `eastus2` | Azure region |
| `network_default_action` | `Allow` | Storage and Key Vault firewall default |
| `allowed_ip_ranges` | `[]` | Public IPs allowed through the firewalls (CI runner) |
| `acr_sku` | `Basic` | |
| `storage_replication_type` | `LRS` | |
| `log_retention_days` | `30` | |
| `key_vault_purge_protection` | `false` | |
| `deploy_app` | `false` | Create the container app |
| `container_image` | `""` | Required when `deploy_app = true`, with an explicit tag |
| `cpu` / `memory` | `1.0` / `2Gi` | Embedding models need memory |
| `min_replicas` / `max_replicas` | `1` / `3` | |
| `ingress_external` | `true` | Public endpoint vs internal load balancer |
| `allowed_ingress_cidrs` | `[]` | Ingress IP allow-list |
| `alert_emails` | `[]` | Enables alerts when `deploy_app` is true |

## Environments

| Setting | dev | prod |
| --- | --- | --- |
| Firewall default | Allow | **Deny** |
| ACR SKU | Basic | Standard |
| Storage replication | LRS | GRS |
| Log retention | 30 d | 90 d |
| Key Vault purge protection | off | **on** |
| CPU / memory | 1 / 2Gi | 2 / 4Gi |
| Replicas | 1-2 | 2-6 |

With `Deny` in prod, Terraform itself must reach Key Vault and storage. Add the runner's egress IP to `allowed_ip_ranges` or use a self-hosted runner inside the network.

## Naming

Resource names derive from `<project>-<env>`. Storage account, registry and Key Vault names are global and restricted, so they get a 5-character `random_string` suffix.

## Why two-phase deployment

The container app needs an image that already exists in the registry, but the registry is created by the same configuration. Therefore:

1. Apply with `deploy_app = false` (everything except the app and alerts).
2. Push an image (`app-deploy` workflow).
3. Apply with `deploy_app = true` and `container_image`.

After that, `app-deploy` rolls new images with `az containerapp update`, and Terraform ignores image drift (`ignore_changes = [template[0].container[0].image]`).

## Storage and state design

- `documents` share: mounted **read-only** at `/mnt/data/documents`. Upload documents and `manifest.json` here.
- `traces` share: mounted read-write at `/mnt/data/traces`.
- The vector index is **not** on the share (SMB and ChromaDB locking); it is rebuilt in memory on start.
- Remote state: created once by `infra/bootstrap` (versioned, soft-delete, TLS 1.2, private container). Copy its outputs into `envs/*.backend.hcl`.

## Identity and secrets

A user-assigned managed identity gets `AcrPull` on the registry and `Key Vault Secrets User` on the vault. The API key is a Terraform `random_password` written to Key Vault and referenced by the app as a Key Vault secret reference, so it never appears as a plain-text app setting. It does exist in Terraform state; protect the state account.

## Local validation

```powershell
cd infra
terraform fmt -recursive -check
terraform init -backend=false
terraform validate
cd ..; python -m pytest tests/test_infra_static.py -v
```

## Cost notes

Container Apps consumption plan, Basic/Standard ACR, LRS/GRS storage and Log Analytics ingestion are the main costs. `dev` with `min_replicas = 1` is not scale-to-zero because the cold start loads ML models; set `min_replicas = 0` only if cold-start latency is acceptable.
