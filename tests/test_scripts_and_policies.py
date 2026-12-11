"""Regression tests for AtlasIDP governance policies, GitOps manifests, docs, and DR scripts."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_scp_and_fis_json_files_valid_and_placeholder_free() -> None:
    scp_dir = REPO_ROOT / "security" / "scp"
    for json_path in sorted(scp_dir.glob("*.json")):
        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert "Statement" in data and len(data["Statement"]) >= 1, json_path

    fis_path = REPO_ROOT / "docs" / "dr-reports" / "fis-experiments.json"
    raw = fis_path.read_text(encoding="utf-8")
    assert "123456789012" not in raw
    assert "00000000-0000-0000-0000-000000000000" not in raw
    fis_data = json.loads(raw)
    assert len(fis_data["scenarios"]) >= 5


def test_rollout_ports_probes_services_ingress_and_hardening() -> None:
    rollout = yaml.safe_load((REPO_ROOT / "gitops" / "rollouts" / "mlops-rollout.yaml").read_text())
    assert rollout["metadata"]["namespace"] == "mlops-production"
    pod_meta = rollout["spec"]["template"]["metadata"]
    assert pod_meta["annotations"]["prometheus.io/port"] == "8000"
    container = rollout["spec"]["template"]["spec"]["containers"][0]
    assert container["ports"][0]["containerPort"] == 8000
    assert container["readinessProbe"]["httpGet"]["path"] == "/ready"
    assert container["livenessProbe"]["httpGet"]["path"] == "/health"

    services = list(yaml.safe_load_all((REPO_ROOT / "gitops" / "rollouts" / "services.yaml").read_text()))
    service_names = {doc["metadata"]["name"] for doc in services}
    assert {"mlops-inference-api-stable", "mlops-inference-api-canary"} <= service_names

    ingress = yaml.safe_load((REPO_ROOT / "gitops" / "rollouts" / "ingress.yaml").read_text())
    assert ingress["metadata"]["name"] == "mlops-inference-ingress"
    assert ingress["metadata"]["namespace"] == "mlops-production"

    hardening_docs = list(yaml.safe_load_all((REPO_ROOT / "gitops" / "rollouts" / "hardening.yaml").read_text()))
    assert {doc["kind"] for doc in hardening_docs} == {"NetworkPolicy", "PodDisruptionBudget", "HorizontalPodAutoscaler"}

    app_k8s_dir = REPO_ROOT / "applications" / "mlops-service" / "k8s"
    assert (app_k8s_dir / "network-policy.yaml").exists()
    assert (app_k8s_dir / "pdb.yaml").exists()
    assert (app_k8s_dir / "hpa.yaml").exists()

    for overlay in ("mumbai", "sydney"):
        text = (REPO_ROOT / "gitops" / "clusters" / overlay / "kustomization.yaml").read_text()
        assert "123456789012" not in text


def test_no_local_file_uri_leaks_in_docs() -> None:
    skip_dirs = {".venv", ".git", "generated-services", "node_modules"}
    md_files = [
        p
        for p in REPO_ROOT.rglob("*.md")
        if not any(part in skip_dirs for part in p.relative_to(REPO_ROOT).parts)
    ]
    for md in md_files:
        text = md.read_text(encoding="utf-8")
        assert "file:///home/" not in text and "](file://" not in text, f"Unexpected local file:// link in {md}"


@pytest.mark.parametrize(
    "forbidden_env",
    ["production", "prod", "shared", "shared-services", "management", "security", "mumbai", "sydney", "unknown"],
)
def test_teardown_script_blocks_protected_environments(forbidden_env: str) -> None:
    script = REPO_ROOT / "scripts" / "teardown.sh"
    res = subprocess.run(
        ["bash", str(script), "--environment", forbidden_env],
        check=False,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 2, res.stderr


def test_teardown_script_help_and_dr_failover_dry_run_without_aws_cli(tmp_path: Path) -> None:
    teardown = REPO_ROOT / "scripts" / "teardown.sh"
    assert subprocess.run(["bash", "-n", str(teardown)], check=False, capture_output=True).returncode == 0
    help_res = subprocess.run(["bash", str(teardown), "--help"], check=False, capture_output=True, text=True)
    assert help_res.returncode == 0
    assert "DESTROY <env> <12-digit-account-id>" in help_res.stdout

    # Create a PATH without `aws` binary to verify --dry-run works on fresh hosts without AWS CLI
    minimal_bin = tmp_path / "bin"
    minimal_bin.mkdir()
    for tool in ("bash", "date", "printf", "cat", "basename", "grep", "sed", "tr", "head", "tail", "sleep", "mktemp", "rm"):
        for candidate in (Path("/bin") / tool, Path("/usr/bin") / tool):
            if candidate.exists():
                (minimal_bin / tool).symlink_to(candidate)
                break
    stripped_env = dict(os.environ, PATH=str(minimal_bin))

    failover = REPO_ROOT / "docs" / "dr-reports" / "dr-failover.sh"
    assert subprocess.run(["bash", "-n", str(failover)], check=False, capture_output=True).returncode == 0
    for mode in ("failover", "switchover", "promote-replica"):
        res = subprocess.run(
            ["/bin/bash", str(failover), "--dry-run", "--mode", mode],
            check=False,
            capture_output=True,
            text=True,
            env=stripped_env,
        )
        assert res.returncode == 0, (mode, res.stdout, res.stderr)
