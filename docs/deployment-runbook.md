# Deployment Runbook

Assumes an Azure subscription, the Azure CLI, Terraform >= 1.6 and a GitHub repository with the OIDC setup from [cicd.md](cicd.md).

## 1. Bootstrap remote state (once)

```powershell
az login
$env:ARM_SUBSCRIPTION_ID = (az account show --query id -o tsv)
cd infra\bootstrap
terraform init
terraform apply
```

Copy `storage_account_name` into `infra/envs/dev.backend.hcl` and `prod.backend.hcl` (replace `REPLACE_WITH_BOOTSTRAP_OUTPUT`). The bootstrap state is local; keep `infra/bootstrap/terraform.tfstate` safe or migrate it.

## 2. Deploy base infrastructure (no app yet)

Locally:

```powershell
cd infra
terraform init -backend-config=envs/dev.backend.hcl
terraform plan  -var-file=envs/dev.tfvars -out=tfplan
terraform apply tfplan
```

Or run the **terraform-deploy** workflow with `environment=dev`, `action=apply`, `deploy_app=false`.

This creates the resource group, network, Log Analytics, storage, registry and Key Vault.

## 3. Upload documents

```powershell
$st  = terraform output -raw storage_account_name
$key = az storage account keys list -n $st --query "[0].value" -o tsv
az storage file upload-batch --account-name $st --account-key $key --destination documents --source ..\data\documents
```

Include `manifest.json`; without it every document defaults to `restricted`/`exec`.

## 4. Build and push the image

Run **app-deploy** (`environment=dev`), or manually:

```powershell
$acr = terraform output -raw acr_name
az acr build --registry $acr --image rag-qa:v1 --file ..\Dockerfile ..
```

## 5. Create the app

Re-run **terraform-deploy** with `deploy_app=true` and `container_image=<acr>.azurecr.io/rag-qa:v1`, or locally:

```powershell
terraform apply -var-file=envs/dev.tfvars -var deploy_app=true -var container_image=$acr.azurecr.io/rag-qa:v1
```

Add `alert_emails = ["oncall@example.com"]` to the tfvars to enable alerts.

## 6. Verify

```powershell
$url = terraform output -raw app_url
curl "$url/healthz"
$kv  = az keyvault list -g rg-ragqa-dev --query "[0].name" -o tsv
$api = az keyvault secret show --vault-name $kv --name rag-api-key --query value -o tsv
curl -s "$url/readyz"
curl -s -X POST "$url/ask" -H "Content-Type: application/json" -H "X-API-Key: $api" -d '{\"question\":\"What was Q3 revenue?\",\"user_role\":\"intern\"}'
```

Expect a refusal for `intern` and `$48.6 million` for `finance_manager`. `/readyz` can take a minute on first call.

## Updating

| Change | Action |
| --- | --- |
| Code | Merge to main; `app-deploy` rolls a new revision |
| Documents | Upload to the share, then restart the revision so the index rebuilds |
| Infra | PR; review the plan comment; run `terraform-deploy` |
| Sizing | Edit tfvars; `terraform-deploy` |

Restart a revision:

```powershell
az containerapp revision restart -g rg-ragqa-dev -n ragqa-dev-api --revision <name>
```

## Rollback

```powershell
az containerapp revision list -g rg-ragqa-prod -n ragqa-prod-api -o table
az containerapp revision activate -g rg-ragqa-prod -n ragqa-prod-api --revision <previous>
```

Or re-run `app-deploy` from the earlier commit. Image tags are commit SHAs, so every release is reproducible.

## Rotate the API key

```powershell
terraform apply -replace="random_password.api_key" -var-file=envs/prod.tfvars
```

Restart the app so it reads the new value, and update callers.

## Teardown

```powershell
terraform destroy -var-file=envs/dev.tfvars
```

Key Vaults are soft-deleted; with purge protection (prod) the name stays reserved for the retention period.
