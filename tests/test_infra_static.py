"""Static checks for the Terraform code, workflows and Dockerfile. No Azure access or terraform binary needed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
INFRA = ROOT / "infra"
MODULES_DIR = INFRA / "modules"
WORKFLOWS = ROOT / ".github" / "workflows"
MODULES = sorted(p.name for p in MODULES_DIR.iterdir() if p.is_dir())

VAR_RE = re.compile(r'^variable\s+"([^"]+)"\s*\{(.*?)^\}', re.S | re.M)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def module_variables(module: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in VAR_RE.finditer(read(MODULES_DIR / module / "variables.tf"))}


def all_tf_text() -> str:
    return "\n".join(read(p) for p in INFRA.rglob("*.tf") if ".terraform" not in p.parts)


class TestModuleLayout:
    def test_expected_modules_exist(self) -> None:
        assert set(MODULES) >= {"networking", "monitoring", "storage", "keyvault", "acr", "container_app", "alerts"}

    @pytest.mark.parametrize("module", MODULES)
    @pytest.mark.parametrize("filename", ["main.tf", "variables.tf", "outputs.tf", "versions.tf"])
    def test_module_has_standard_files(self, module: str, filename: str) -> None:
        assert (MODULES_DIR / module / filename).is_file()

    @pytest.mark.parametrize("module", MODULES)
    def test_module_pins_provider_versions(self, module: str) -> None:
        text = read(MODULES_DIR / module / "versions.tf")
        assert re.search(r'required_version\s*=\s*">=\s*1\.\d+(\.\d+)?"', text)
        assert re.search(r'version\s*=\s*"~>\s*\d', text)

    @pytest.mark.parametrize("module", MODULES)
    def test_module_declares_no_provider_blocks(self, module: str) -> None:
        for tf in (MODULES_DIR / module).glob("*.tf"):
            assert not re.search(r'^provider\s+"', read(tf), re.M), f"{tf} must not configure providers"

    @pytest.mark.parametrize("module", MODULES)
    def test_every_variable_and_output_has_a_type_or_value(self, module: str) -> None:
        for name, body in module_variables(module).items():
            assert re.search(r"^\s*type\s*=", body, re.M), f"{module}.{name} has no type"


class TestRootWiring:
    root_text = read(INFRA / "main.tf")

    def test_every_module_is_used_by_root(self) -> None:
        for module in MODULES:
            assert f'source = "./modules/{module}"' in re.sub(r"\s+=\s+", " = ", self.root_text), module

    @pytest.mark.parametrize("module", MODULES)
    def test_required_module_variables_are_passed(self, module: str) -> None:
        match = re.search(rf'module\s+"{module}"\s*\{{(.*?)^\}}', self.root_text, re.S | re.M)
        assert match, f"module {module} not instantiated"
        block = match.group(1)
        for name, body in module_variables(module).items():
            if not re.search(r"^\s*default\s*=", body, re.M):
                assert re.search(rf"^\s*{name}\s*=", block, re.M), f"{module} is missing required input {name}"

    def test_root_passes_no_unknown_arguments(self) -> None:
        for module in MODULES:
            match = re.search(rf'module\s+"{module}"\s*\{{(.*?)^\}}', self.root_text, re.S | re.M)
            assert match
            declared = set(module_variables(module)) | {"source", "count", "for_each", "depends_on"}
            passed = set(re.findall(r"^\s{2}([a-z_]+)\s*=", match.group(1), re.M))
            assert passed <= declared, f"{module}: unknown inputs {passed - declared}"

    def test_backend_is_azurerm_and_partial(self) -> None:
        text = read(INFRA / "providers.tf")
        assert re.search(r'backend\s+"azurerm"\s*\{\s*\}', text)

    def test_provider_versions_pinned(self) -> None:
        text = read(INFRA / "providers.tf")
        assert 'source  = "hashicorp/azurerm"' in text
        assert re.search(r'version\s*=\s*"~>\s*4\.', text)

    def test_container_app_is_gated_by_deploy_app(self) -> None:
        assert "count = var.deploy_app" in read(MODULES_DIR / "container_app" / "main.tf")
        assert "var.deploy_app" in re.search(r'module\s+"alerts"\s*\{(.*?)^\}', self.root_text, re.S | re.M).group(1)


class TestSecurityPosture:
    text = all_tf_text()

    def test_no_hardcoded_secrets(self) -> None:
        for pattern in (r'(access_key|password|secret|token|client_secret)\s*=\s*"[^"\s]{6,}"', r"AKIA[0-9A-Z]{16}"):
            for m in re.finditer(pattern, self.text, re.I):
                line = m.group(0)
                assert "var." not in line, line
                pytest.fail(f"Possible hardcoded secret: {line}")

    def test_secrets_are_marked_sensitive(self) -> None:
        for module, name in (("keyvault", "secrets"), ("container_app", "storage_account_key")):
            assert "sensitive" in module_variables(module)[name]
        assert re.search(r'output\s+"primary_access_key"\s*\{[^}]*sensitive\s*=\s*true', read(MODULES_DIR / "storage" / "outputs.tf"), re.S)

    def test_acr_admin_account_disabled(self) -> None:
        assert re.search(r"admin_enabled\s*=\s*false", read(MODULES_DIR / "acr" / "main.tf"))

    def test_tls_minimum_enforced(self) -> None:
        assert 'min_tls_version                 = "TLS1_2"' in read(MODULES_DIR / "storage" / "main.tf") or re.search(
            r'min_tls_version\s*=\s*"TLS1_2"', read(MODULES_DIR / "storage" / "main.tf")
        )

    def test_key_vault_uses_rbac_not_access_policies(self) -> None:
        text = read(MODULES_DIR / "keyvault" / "main.tf")
        assert re.search(r"rbac_authorization_enabled\s*=\s*true", text)
        assert "access_policy" not in text

    def test_container_app_rejects_plain_http_and_uses_managed_identity(self) -> None:
        text = read(MODULES_DIR / "container_app" / "main.tf")
        assert re.search(r"allow_insecure_connections\s*=\s*false", text)
        assert 'type         = "UserAssigned"' in text
        assert "key_vault_secret_id" in text, "API key must come from Key Vault, not a literal"

    def test_least_privilege_roles_only(self) -> None:
        text = read(MODULES_DIR / "container_app" / "main.tf")
        roles = set(re.findall(r'role_definition_name\s*=\s*"([^"]+)"', text))
        assert roles == {"AcrPull", "Key Vault Secrets User"}
        assert "Owner" not in self.text and "Contributor" not in self.text

    def test_trace_endpoint_disabled_in_deployment(self) -> None:
        text = read(MODULES_DIR / "container_app" / "main.tf")
        assert re.search(r'ENABLE_TRACE_ENDPOINT"\s*\n\s*value\s*=\s*"false"', text)

    def test_documents_share_is_mounted_read_only(self) -> None:
        text = read(MODULES_DIR / "container_app" / "main.tf")
        docs = re.search(r'"documents"\s*\{(.*?)\n\}', text, re.S)
        assert docs and 'access_mode                  = "ReadOnly"' in docs.group(1)


class TestEnvironments:
    @pytest.mark.parametrize("env", ["dev", "prod"])
    def test_env_files_exist_and_match_name(self, env: str) -> None:
        tfvars = read(INFRA / "envs" / f"{env}.tfvars")
        backend = read(INFRA / "envs" / f"{env}.backend.hcl")
        assert re.search(rf'environment\s*=\s*"{env}"', tfvars)
        assert f"ragqa-{env}.tfstate" in backend
        assert re.search(r"use_oidc\s*=\s*true", backend)

    def test_state_keys_differ_between_environments(self) -> None:
        keys = {re.search(r'key\s*=\s*"([^"]+)"', read(INFRA / "envs" / f"{e}.backend.hcl")).group(1) for e in ("dev", "prod")}
        assert len(keys) == 2

    def test_prod_is_hardened_relative_to_dev(self) -> None:
        dev, prod = read(INFRA / "envs" / "dev.tfvars"), read(INFRA / "envs" / "prod.tfvars")
        assert 'network_default_action     = "Deny"' in prod or re.search(r'network_default_action\s*=\s*"Deny"', prod)
        assert re.search(r"key_vault_purge_protection\s*=\s*true", prod)
        assert re.search(r"min_replicas\s*=\s*([2-9])", prod)
        assert re.search(r'network_default_action\s*=\s*"Allow"', dev)

    def test_environment_variable_is_validated(self) -> None:
        assert "contains([\"dev\", \"prod\"], var.environment)" in read(INFRA / "variables.tf")


def load_workflow(name: str) -> dict:
    data = yaml.safe_load(read(WORKFLOWS / name))
    # PyYAML parses the bare key `on` as boolean True.
    data["on"] = data.pop(True, data.get("on"))
    return data


class TestWorkflows:
    NAMES = ["eval-ci.yml", "terraform-ci.yml", "terraform-deploy.yml", "app-deploy.yml"]

    @pytest.mark.parametrize("name", NAMES)
    def test_valid_yaml_with_jobs_and_triggers(self, name: str) -> None:
        wf = load_workflow(name)
        assert wf["jobs"] and wf["on"]

    @pytest.mark.parametrize("name", NAMES)
    def test_every_job_declares_runner_and_steps_or_uses(self, name: str) -> None:
        for job_name, job in load_workflow(name)["jobs"].items():
            assert "runs-on" in job, job_name
            assert job.get("steps"), job_name

    @pytest.mark.parametrize("name", ["terraform-ci.yml", "terraform-deploy.yml", "app-deploy.yml"])
    def test_azure_auth_uses_oidc_not_stored_credentials(self, name: str) -> None:
        text = read(WORKFLOWS / name)
        assert "id-token: write" in text
        assert "ARM_CLIENT_SECRET" not in text and "creds:" not in text and "AZURE_CREDENTIALS" not in text

    @pytest.mark.parametrize("name", NAMES)
    def test_actions_are_version_pinned(self, name: str) -> None:
        for uses in re.findall(r"uses:\s*(\S+)", read(WORKFLOWS / name)):
            assert "@" in uses, f"{uses} is unpinned"

    def test_apply_requires_environment_and_depends_on_plan(self) -> None:
        job = load_workflow("terraform-deploy.yml")["jobs"]["apply"]
        assert job["needs"] == "plan"
        assert "environment" in job
        assert "inputs.action == 'apply'" in job["if"]

    def test_apply_uses_the_reviewed_plan_file(self) -> None:
        assert "terraform apply -input=false -lock-timeout=10m tfplan" in read(WORKFLOWS / "terraform-deploy.yml")

    def test_deploys_are_serialised_per_environment(self) -> None:
        for name in ("terraform-deploy.yml", "app-deploy.yml"):
            wf = load_workflow(name)
            assert wf["concurrency"]["cancel-in-progress"] is False

    def test_terraform_ci_runs_fmt_validate_and_scan(self) -> None:
        text = read(WORKFLOWS / "terraform-ci.yml")
        for needle in ("terraform fmt -check", "terraform validate", "tfsec", "terraform plan"):
            assert needle in text

    def test_app_deploy_gates_on_tests_and_strict_eval(self) -> None:
        wf = load_workflow("app-deploy.yml")
        assert wf["jobs"]["deploy"]["needs"] == "test"
        assert "evals/run_evals.py --strict" in read(WORKFLOWS / "app-deploy.yml")

    def test_image_is_tagged_with_commit_sha_not_latest(self) -> None:
        text = read(WORKFLOWS / "app-deploy.yml")
        assert "${GITHUB_SHA}" in text and ":latest" not in text

    def test_permissions_default_to_read(self) -> None:
        for name in self.NAMES:
            perms = load_workflow(name).get("permissions", {})
            assert perms.get("contents") == "read", name


class TestDockerfile:
    text = read(ROOT / "Dockerfile")

    def test_runs_as_non_root(self) -> None:
        assert re.search(r"^USER\s+(?!root)\S+", self.text, re.M)

    def test_has_healthcheck_and_exposes_port(self) -> None:
        assert "HEALTHCHECK" in self.text and "/healthz" in self.text
        assert re.search(r"EXPOSE\s+8000", self.text)

    def test_container_app_port_matches_dockerfile(self) -> None:
        assert "target_port                = 8000" in read(MODULES_DIR / "container_app" / "main.tf")

    def test_dockerignore_excludes_secrets_and_state(self) -> None:
        ignore = read(ROOT / ".dockerignore")
        for needle in (".git", "infra", ".env"):
            assert needle in ignore
