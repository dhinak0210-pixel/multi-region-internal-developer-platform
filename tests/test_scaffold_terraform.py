"""Tests for self-service Backstage skeleton & Terraform provisioning generation."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import main as unified_main

client = TestClient(unified_main.app)


AUTH_HEADERS = {"Authorization": "Bearer dev-token"}


@pytest.fixture
def isolated_output(monkeypatch, tmp_path: Path) -> Path:
    """Direct scaffold output into a temporary directory during tests with RBAC tokens enabled."""
    unified_main.portal_module._reset_rate_limiter()
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(tmp_path))
    monkeypatch.setenv(
        "ATLASIDP_RBAC_TOKENS_JSON",
        '{"dev-token":{"subject":"alice","roles":["developer"]},"admin-token":{"subject":"bob","roles":["platform-admin"]}}',
    )
    return tmp_path


def _post_scaffold(overrides: dict[str, str]) -> dict:
    payload = {
        "service_name": "test-mlops-svc",
        "team_name": "mlops",
        "environment": "staging",
        "aws_region": "ap-south-1",
        "application_type": "inference-api",
        "cpu_limit": "500m",
        "memory_limit": "512Mi",
        "deployment_strategy": "canary",
        "init_git": "false",
    }
    payload.update(overrides)
    res = client.post("/api/scaffold", data=payload, headers=AUTH_HEADERS)
    assert res.status_code == 200, res.text
    return res.json()


def test_app_only_scaffold_omits_terraform(isolated_output: Path) -> None:
    body = _post_scaffold(
        {
            "service_name": "app-only-svc",
            "enable_s3_bucket": "false",
            "enable_ecr_repository": "false",
            "enable_iam_role": "false",
        }
    )
    assert body["terraform_enabled"] is False
    assert body["files_created"] == 19
    assert not (isolated_output / "app-only-svc" / "terraform").exists()
    assert (isolated_output / "app-only-svc" / "README.md").exists()
    assert (isolated_output / "app-only-svc" / "k8s" / "deployment.yaml").exists()
    assert (isolated_output / "app-only-svc" / "helm" / "mlops" / "values.yaml").exists()


def test_s3_only_scaffold_generates_hardened_s3_tf(isolated_output: Path) -> None:
    body = _post_scaffold(
        {
            "service_name": "s3-only-svc",
            "enable_s3_bucket": "true",
            "enable_ecr_repository": "false",
            "enable_iam_role": "false",
        }
    )
    assert body["terraform_enabled"] is True
    assert body["requested_resources"] == {
        "s3_bucket": True,
        "ecr_repository": False,
        "iam_role": False,
        "iam_permission_profile": None,
    }
    main_tf = (isolated_output / "s3-only-svc" / "terraform" / "main.tf").read_text()
    assert 'resource "aws_s3_bucket" "artifacts"' in main_tf
    assert 'resource "aws_s3_bucket_public_access_block" "artifacts"' in main_tf
    assert 'resource "aws_ecr_repository"' not in main_tf
    assert 'resource "aws_iam_role" "workload"' not in main_tf


def test_ecr_only_scaffold_generates_immutable_ecr_tf(isolated_output: Path) -> None:
    body = _post_scaffold(
        {
            "service_name": "ecr-only-svc",
            "enable_s3_bucket": "false",
            "enable_ecr_repository": "true",
            "enable_iam_role": "false",
        }
    )
    assert body["terraform_enabled"] is True
    main_tf = (isolated_output / "ecr-only-svc" / "terraform" / "main.tf").read_text()
    assert 'resource "aws_ecr_repository" "service"' in main_tf
    assert 'image_tag_mutability = "IMMUTABLE"' in main_tf
    assert "scan_on_push = true" in main_tf
    assert 'resource "aws_s3_bucket"' not in main_tf
    assert 'resource "aws_iam_role" "workload"' not in main_tf


@pytest.mark.parametrize(
    "profile,expected_action",
    [
        ("read-only-artifacts", '"s3:GetObject"'),
        ("read-write-artifacts", '"s3:PutObject"'),
        ("minimal-metrics", '"cloudwatch:PutMetricData"'),
    ],
)
def test_iam_only_scaffold_profiles_and_validation(
    isolated_output: Path, profile: str, expected_action: str
) -> None:
    body = _post_scaffold(
        {
            "service_name": f"iam-{profile}",
            "enable_s3_bucket": "false",
            "enable_ecr_repository": "false",
            "enable_iam_role": "true",
            "iam_permission_profile": profile,
        }
    )
    assert body["terraform_enabled"] is True
    tf_dir = isolated_output / f"iam-{profile}" / "terraform"
    main_tf = (tf_dir / "main.tf").read_text()
    assert 'resource "aws_iam_role" "workload"' in main_tf
    assert expected_action in main_tf
    assert "AdministratorAccess" not in main_tf
    assert "iam:*" not in main_tf
    if shutil.which("terraform"):
        fmt = subprocess.run(
            ["terraform", "fmt", "-check", str(tf_dir)],
            check=False,
            capture_output=True,
            text=True,
        )
        assert fmt.returncode == 0, fmt.stdout + fmt.stderr


def test_all_resources_scaffold_zip_and_terraform_validate(isolated_output: Path) -> None:
    body = _post_scaffold(
        {
            "service_name": "full-stack-mlops",
            "aws_region": "ap-southeast-2",
            "enable_s3_bucket": "true",
            "enable_ecr_repository": "true",
            "enable_iam_role": "true",
            "iam_permission_profile": "read-write-artifacts",
            "owner_email": "ml@atlasidp.internal",
            "cost_center": "CC-9001",
        }
    )
    assert body["files_created"] == 25
    tf_dir = isolated_output / "full-stack-mlops" / "terraform"
    main_tf = (tf_dir / "main.tf").read_text()
    assert "aws_s3_bucket" in main_tf
    assert "aws_ecr_repository" in main_tf
    assert "aws_iam_role" in main_tf
    assert "123456789012" not in main_tf

    dl = client.get(body["download_url"], headers=AUTH_HEADERS)
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
        names = set(zf.namelist())
        assert "full-stack-mlops/terraform/main.tf" in names
        assert "full-stack-mlops/README.md" in names
        assert "full-stack-mlops/app/main.py" in names

    if shutil.which("terraform") and os.path.isdir("/tmp/tf-plugin-cache"):
        env = dict(os.environ, TF_PLUGIN_CACHE_DIR="/tmp/tf-plugin-cache", TF_PLUGIN_CACHE_MAY_BREAK_DEPENDENCY_LOCK_FILE="true")
        init_res = subprocess.run(
            ["terraform", f"-chdir={tf_dir}", "init", "-backend=false", "-input=false"],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
        assert init_res.returncode == 0, init_res.stderr
        val_res = subprocess.run(
            ["terraform", f"-chdir={tf_dir}", "validate"],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
        assert val_res.returncode == 0, val_res.stderr


@pytest.mark.parametrize(
    "overrides",
    [
        {"service_name": "Invalid_Caps"},
        {"service_name": "a" * 41},
        {"aws_region": "us-east-1"},
        {"environment": "prod"},
        {"iam_permission_profile": "AdministratorAccess"},
        {"iam_permission_profile": "iam:*"},
        {"aws_account_id": "not-12-digits"},
        {"s3_noncurrent_expiration_days": "2"},
        {"enable_s3_bucket": "maybe"},
    ],
)
def test_scaffold_rejects_invalid_and_privileged_inputs(
    isolated_output: Path, overrides: dict[str, str]
) -> None:
    payload = {
        "service_name": "valid-svc",
        "team_name": "mlops",
        "environment": "dev",
        "aws_region": "ap-south-1",
        "init_git": "false",
    }
    payload.update(overrides)
    res = client.post("/api/scaffold", data=payload, headers=AUTH_HEADERS)
    assert res.status_code == 400


def test_default_init_git_succeeds_without_global_gitconfig(monkeypatch, tmp_path: Path) -> None:
    unified_main.portal_module._reset_rate_limiter()
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(tmp_path / "out"))
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    monkeypatch.setenv(
        "ATLASIDP_RBAC_TOKENS_JSON",
        '{"dev-token":{"subject":"alice","roles":["developer"]}}',
    )

    res = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data={
            "service_name": "no-gitconfig-svc",
            "team_name": "mlops",
            "environment": "dev",
            "aws_region": "ap-south-1",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["output_mode"] in {"local-git", "local-no-git"}
    assert (tmp_path / "out" / "no-gitconfig-svc" / "catalog-info.yaml").exists()


def test_duplicate_scaffold_returns_409_unless_overwrite(isolated_output: Path) -> None:
    payload = {
        "service_name": "dup-check-svc",
        "team_name": "mlops",
        "environment": "dev",
        "aws_region": "ap-south-1",
        "init_git": "false",
    }
    first = client.post("/api/scaffold", data=payload, headers=AUTH_HEADERS)
    assert first.status_code == 200

    second = client.post("/api/scaffold", data=payload, headers=AUTH_HEADERS)
    assert second.status_code == 409

    payload["overwrite"] = "true"
    third = client.post("/api/scaffold", data=payload, headers=AUTH_HEADERS)
    assert third.status_code == 200


def test_auth_rbac_and_rate_limiting(monkeypatch, tmp_path: Path) -> None:
    unified_main.portal_module._reset_rate_limiter()
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(tmp_path))
    monkeypatch.setenv(
        "ATLASIDP_RBAC_TOKENS_JSON",
        '{"dev-token":{"subject":"alice","roles":["developer"]},"admin-token":{"subject":"bob","roles":["platform-admin"]}}',
    )

    unauth = client.post("/api/scaffold", data={"service_name": "auth-test-1"})
    assert unauth.status_code == 401

    bad = client.post("/api/scaffold", data={"service_name": "auth-test-1"}, headers={"Authorization": "Bearer wrong"})
    assert bad.status_code == 401

    prod_denied = client.post(
        "/api/scaffold",
        data={"service_name": "auth-test-1", "environment": "production", "init_git": "false"},
        headers={"Authorization": "Bearer dev-token"},
    )
    assert prod_denied.status_code == 403

    ok = client.post(
        "/api/scaffold",
        data={"service_name": "auth-test-2", "environment": "dev", "init_git": "false"},
        headers={"Authorization": "Bearer dev-token"},
    )
    assert ok.status_code == 200
    assert ok.json()["actor"] == "alice"

    prod_ok = client.post(
        "/api/scaffold",
        data={"service_name": "auth-test-3", "environment": "production", "init_git": "false"},
        headers={"X-API-Key": "admin-token"},
    )
    assert prod_ok.status_code == 200

    # Rate limiter test with authenticated caller + fail-closed default when unconfigured
    unified_main.portal_module._reset_rate_limiter()
    monkeypatch.setenv("ATLASIDP_RATE_LIMIT_PER_MIN", "2")
    assert client.post("/predict", json={"features": [0.1, 0.2]}, headers=AUTH_HEADERS).status_code == 200
    assert client.post("/predict", json={"features": [0.1, 0.2]}, headers=AUTH_HEADERS).status_code == 200
    limited = client.post("/predict", json={"features": [0.1, 0.2]}, headers=AUTH_HEADERS)
    assert limited.status_code == 429
    assert limited.headers.get("retry-after") == "60"

    monkeypatch.delenv("ATLASIDP_RBAC_TOKENS_JSON")
    assert client.post("/predict", json={"features": [0.1, 0.2]}).status_code == 401


def test_custom_cpu_memory_limits_render_in_zip_and_invalid_return_400(
    isolated_output: Path,
) -> None:
    """Verify invalid resource quantities return 400 and custom values render in downloaded .zip manifests."""
    for bad_payload in (
        {"cpu_limit": "999999cores", "memory_limit": "512Mi"},
        {"cpu_limit": "500m", "memory_limit": "999999GB"},
        {"cpu_limit": "0", "memory_limit": "512Mi"},
        {"cpu_limit": "500m", "memory_limit": "512"},
    ):
        err = client.post(
            "/api/scaffold",
            headers=AUTH_HEADERS,
            data={
                "service_name": "invalid-limits-svc",
                "environment": "dev",
                "aws_region": "ap-south-1",
                "init_git": "false",
                **bad_payload,
            },
        )
        assert err.status_code == 400, f"Expected 400 for {bad_payload}, got {err.status_code}: {err.text}"

    res = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data={
            "service_name": "custom-zip-limits-svc",
            "team_name": "mlops",
            "environment": "staging",
            "aws_region": "ap-south-1",
            "cpu_limit": "1000m",
            "memory_limit": "1Gi",
            "init_git": "false",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["resources"]["cpu_limit"] == "1000m"
    assert res.json()["resources"]["memory_limit"] == "1Gi"

    zip_res = client.get("/api/scaffold/download/custom-zip-limits-svc.zip", headers=AUTH_HEADERS)
    assert zip_res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_res.content)) as zf:
        k8s_deploy = yaml.safe_load(
            zf.read("custom-zip-limits-svc/k8s/deployment.yaml").decode("utf-8")
        )
        helm_values = yaml.safe_load(
            zf.read("custom-zip-limits-svc/helm/mlops/values.yaml").decode("utf-8")
        )
        catalog_info = yaml.safe_load(
            zf.read("custom-zip-limits-svc/catalog-info.yaml").decode("utf-8")
        )

    container_resources = k8s_deploy["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert container_resources["limits"] == {"cpu": "1000m", "memory": "1Gi"}
    assert container_resources["requests"] == {"cpu": "500m", "memory": "512Mi"}

    assert helm_values["resources"]["limits"] == {"cpu": "1000m", "memory": "1Gi"}
    assert helm_values["resources"]["requests"] == {"cpu": "500m", "memory": "512Mi"}

    assert catalog_info["metadata"]["annotations"]["atlasidp.io/cpu-limit"] == "1000m"
    assert catalog_info["metadata"]["annotations"]["atlasidp.io/memory-limit"] == "1Gi"
