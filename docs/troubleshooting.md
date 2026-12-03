# Troubleshooting

## Application

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Everything answers "I don't have enough information" | Documents missing `manifest.json`, so all default to `restricted`/`exec` | Upload the manifest; check `access_defaulted` in traces |
| A role gets a refusal for a document it should see | Role not in `allowed_roles`, or role string differs | Check the manifest; roles are lower-cased |
| Identifier lookup refused (for example L4 midpoint) | PDF table flattened, identifier and value on different lines | Ensure the row identifier is covered by `PDF_TABLE_ROW_ID_RE`; see [ingestion-and-chunking.md](ingestion-and-chunking.md) |
| `PermissionError: Unauthorized chunk ...` | Retrieval filter bug: a disallowed chunk surfaced | Treat as a security defect; inspect `access_filters_applied` |
| First request very slow | Models loading on cold start | Keep `min_replicas >= 1`; models are baked into the image |
| `chromadb ... collection does not exist` in tests | Two in-memory pipelines share a collection name | Use unique `collection_name` or a `persist_dir` |
| `/traces/<id>` returns 404 | Endpoint disabled, ID malformed, or trace unknown | Set `ENABLE_TRACE_ENDPOINT=true`; IDs are `tr_` + 6 hex |
| `/ask` returns 401 | `API_KEY` set and `X-API-Key` missing | Send the key from Key Vault secret `rag-api-key` |
| Eval fails with `ans_xx` refused | Grounding guard too strict for a new document shape | Print the candidate units for the chunk and extend extraction |

## Azure and Terraform

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `subscription_id is a required provider property` | `ARM_SUBSCRIPTION_ID` not set | Export it, or set the repo secret |
| Backend init fails: storage account not found | `REPLACE_WITH_BOOTSTRAP_OUTPUT` still in `*.backend.hcl` | Fill in the bootstrap output |
| 403 creating Key Vault secrets | RBAC role not propagated yet, or firewall `Deny` blocks the runner | The module waits 45 s; add the runner IP to `allowed_ip_ranges` |
| `container_image must be set when deploy_app is true` | Applying the app without an image | Pass `container_image` with a tag |
| Apply fails pulling the image | Image not pushed, or `AcrPull` not propagated | Run `app-deploy`, then re-apply; role assignment can lag a few minutes |
| Subnet error for the environment | Subnet smaller than /23 | Use `/23` or larger for the Container Apps subnet |
| Name already taken | Global names (storage, ACR, Key Vault) collide | The random suffix avoids this; destroy/recreate gives a new suffix |
| Key Vault name reserved after destroy | Soft delete / purge protection | Purge it, or wait out the retention period (not possible in prod with purge protection) |
| Plan wants to change the image every time | `ignore_changes` removed | Restore the `lifecycle` block in `container_app` |
| Pods restart repeatedly | Out of memory | Raise `memory`; check the `restarts` alert |
| `/readyz` times out | Index build on a large corpus | Raise the readiness `timeout`, or persist the index |

## Pipelines

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `AADSTS70021` / no matching federated identity | Federated credential subject does not match the run | Add credentials for `main`, `pull_request` and each environment |
| Plan job skipped on a PR | PR from a fork | Intentional; forks cannot access secrets |
| tfsec fails | New insecure setting | Fix it, or add a justified `#tfsec:ignore:<rule>` comment |
| `terraform fmt -check` fails | Unformatted files | Run `terraform fmt -recursive` |
| Apply waits forever | Awaiting environment approval | Approve in the GitHub Actions run |
| State lock error | Previous run was cancelled | Wait for `-lock-timeout`, or `terraform force-unlock <id>` once sure nobody is running |
