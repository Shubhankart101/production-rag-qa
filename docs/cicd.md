# CI/CD Pipelines (GitHub Actions)

Workflows are in [.github/workflows/](../.github/workflows).

| Workflow | Trigger | Purpose |
| --- | --- | --- |
| `eval-ci.yml` | PR, push to main/master, manual | `pytest` plus strict eval gate (quality and zero leaks) |
| `terraform-ci.yml` | PR/push touching `infra/**` | fmt, validate, static tests, tfsec, plan for dev and prod |
| `terraform-deploy.yml` | Manual | plan, then optional apply behind an approval gate |
| `app-deploy.yml` | Push to main touching app files, or manual | test, strict eval, build in ACR, roll out, smoke test |

```mermaid
flowchart LR
    PR[Pull request] --> EV[eval-ci]
    PR --> TCI[terraform-ci: validate, tfsec, plan]
    M[Merge to main] --> AD[app-deploy: test + eval]
    AD --> B[az acr build, tag = commit SHA]
    B --> U[az containerapp update]
    U --> S[Smoke test /healthz]
    MAN[Manual dispatch] --> TD[terraform-deploy: plan]
    TD --> APR{Environment approval}
    APR --> AP[apply saved plan]
```

## terraform-ci

- **validate** (matrix: `infra`, `infra/bootstrap`): `terraform fmt -check`, `init -backend=false`, `validate`.
- **static-tests**: `tests/test_infra_static.py` (no Azure needed).
- **security**: tfsec on `infra`.
- **plan** (PRs from the same repo only): per environment, OIDC login, `terraform plan`, plan posted as a PR comment. Forks cannot reach secrets.

## terraform-deploy

Inputs: `environment`, `action` (`plan` or `apply`), `deploy_app`, `container_image`.

- The plan is saved as an artifact; **apply uses that exact plan file**, so what was reviewed is what runs.
- `apply` runs in the GitHub environment named after the target (`dev`, `prod`). Configure **required reviewers** on `prod` to get a manual approval.
- Plan jobs use `<env>-plan` environments so they can be given separate secrets or no approval.
- Concurrency group per environment, never cancelled mid-run, plus `-lock-timeout`.

## app-deploy

1. Runs `pytest` and `python evals/run_evals.py --strict`. A leak or regression stops the pipeline before any image exists.
2. Finds the registry in `rg-ragqa-<env>`.
3. `az acr build` builds in Azure (no Docker daemon on the runner) and tags the image with the **commit SHA**, never `latest`.
4. If the app exists, `az containerapp update --image` creates a new revision; otherwise it prints the image to use for the first `terraform-deploy`.
5. Polls `/healthz` for up to 5 minutes.

Rollback: re-run with an older commit, or `az containerapp revision activate` a previous revision (see [deployment-runbook.md](deployment-runbook.md)).

## Authentication: OIDC, no stored credentials

1. Create an app registration (or user-assigned identity) for the pipeline.
2. Add **federated credentials** for the repository: one for the `main` branch, one for `pull_request`, and one per GitHub environment (`dev`, `prod`, `dev-plan`, `prod-plan`). Subject format: `repo:<org>/<repo>:environment:<env>`.
3. Grant it:
   - `Contributor` and `User Access Administrator` (or `Role Based Access Control Administrator`) on the target resource group or subscription, because Terraform creates role assignments.
   - `Storage Blob Data Contributor` on the state storage account.
4. Store these as repository secrets (they are identifiers, not credentials):

| Secret | Value |
| --- | --- |
| `AZURE_CLIENT_ID` | App registration client ID |
| `AZURE_TENANT_ID` | Directory ID |
| `AZURE_SUBSCRIPTION_ID` | Subscription ID |

Do not add `ARM_CLIENT_SECRET` or `AZURE_CREDENTIALS`; a test fails if they appear in the workflows.

## Hardening already applied

- Default `permissions: contents: read`; `id-token: write` only where needed.
- All actions pinned to a major version (a test enforces `@version`).
- Concurrency control per environment.
- Plans reviewed before apply; applies gated by environment approval.

## Azure DevOps

Not provided. The same steps map one-to-one: use a service connection with workload identity federation, the same `terraform` commands, and an environment with approvals.
