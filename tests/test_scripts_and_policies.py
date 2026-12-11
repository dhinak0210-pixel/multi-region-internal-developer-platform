"""Regression tests for AtlasIDP governance policies, GitOps manifests, and DR scripts."""

from __future__ import annotations

import json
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


def test_rollout_ports_probes_and_kustomize_no_fake_account() -> None:
    rollout = yaml.safe_load((REPO_ROOT / "gitops" / "rollouts" / "mlops-rollout.yaml").read_text())
    pod_meta = rollout["spec"]["template"]["metadata"]
    assert pod_meta["annotations"]["prometheus.io/port"] == "8000"
    container = rollout["spec"]["template"]["spec"]["containers"][0]
    assert container["ports"][0]["containerPort"] == 8000
    assert container["readinessProbe"]["httpGet"]["path"] == "/ready"
    assert container["livenessProbe"]["httpGet"]["path"] == "/health"

    for overlay in ("mumbai", "sydney"):
        text = (REPO_ROOT / "gitops" / "clusters" / overlay / "kustomization.yaml").read_text()
        assert "123456789012" not in text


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


def test_teardown_script_help_and_dr_failover_dry_run() -> None:
    teardown = REPO_ROOT / "scripts" / "teardown.sh"
    assert subprocess.run(["bash", "-n", str(teardown)], check=False, capture_output=True).returncode == 0
    help_res = subprocess.run(["bash", str(teardown), "--help"], check=False, capture_output=True, text=True)
    assert help_res.returncode == 0
    assert "DESTROY <env> <12-digit-account-id>" in help_res.stdout

    failover = REPO_ROOT / "docs" / "dr-reports" / "dr-failover.sh"
    assert subprocess.run(["bash", "-n", str(failover)], check=False, capture_output=True).returncode == 0
    for mode in ("failover", "switchover", "promote-replica"):
        res = subprocess.run(
            ["bash", str(failover), "--dry-run", "--mode", mode],
            check=False,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, (mode, res.stderr)
