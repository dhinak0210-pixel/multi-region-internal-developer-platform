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
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import main as unified_main

client = TestClient(unified_main.app)


@pytest.fixture
def isolated_output(monkeypatch, tmp_path: Path) -> Path:
    """Direct scaffold output into a temporary directory during tests."""
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(tmp_path))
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
    res = client.post("/api/scaffold", data=payload)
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

    dl = client.get(body["download_url"])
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
    res = client.post("/api/scaffold", data=payload)
    assert res.status_code == 400
