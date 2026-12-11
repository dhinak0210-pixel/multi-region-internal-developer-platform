"""Regression tests for Kubernetes resource limit validation, template wiring, and Helm rendering."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from main import portal_module as portal_server

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_YAML = REPO_ROOT / "platform" / "templates" / "mlops-service" / "template.yaml"
AUTH_HEADERS = {"Authorization": "Bearer dev-token"}
ADMIN_HEADERS = {"Authorization": "Bearer admin-token"}
TEST_TOKENS_JSON = (
    '{"dev-token":{"sub":"dev-user","roles":["developer"]},'
    '"admin-token":{"sub":"platform-admin","roles":["platform-admin"]}}'
)


@pytest.fixture(autouse=True)
def isolated_portal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    output_dir = tmp_path / "generated-services"
    output_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(output_dir))
    monkeypatch.setenv("ATLASIDP_RBAC_TOKENS_JSON", TEST_TOKENS_JSON)
    monkeypatch.setenv("ATLASIDP_ALLOW_INSECURE_DEV_AUTH", "false")
    monkeypatch.setenv("ATLASIDP_ENV", "production")
    return output_dir


def _helm_render_deployment(chart_dir: Path, release_name: str = "test-mlops") -> dict:
    helm_bin = shutil.which("helm")
    if helm_bin is None:
        pytest.skip("helm binary not found on PATH")

    lint = subprocess.run(
        [helm_bin, "lint", str(chart_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert lint.returncode == 0, f"helm lint failed: {lint.stdout}\n{lint.stderr}"

    rendered = subprocess.run(
        [helm_bin, "template", release_name, str(chart_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rendered.returncode == 0, f"helm template failed: {rendered.stdout}\n{rendered.stderr}"

    docs = [doc for doc in yaml.safe_load_all(rendered.stdout) if isinstance(doc, dict)]
    deployments = [doc for doc in docs if doc.get("kind") == "Deployment"]
    assert len(deployments) == 1, f"Expected 1 rendered Deployment, found {len(deployments)}"
    return deployments[0]


def _base_payload(service_name: str, **overrides: str) -> dict[str, str]:
    payload = {
        "service_name": service_name,
        "team": "ml-platform",
        "environment": "dev",
        "region": "ap-south-1",
        "app_type": "fraud-detection",
        "deployment_strategy": "canary",
        "init_git": "false",
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize("cpu_limit", ["100m", "250m", "500m", "1000m", "1", "2", "4"])
def test_scaffold_valid_cpu_limits_propagate_everywhere(
    tmp_path: Path, cpu_limit: str
) -> None:
    svc = f"cpu-{cpu_limit.lower()}-svc"
    client = TestClient(portal_server.app)
    res = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload(svc, cpu_limit=cpu_limit, memory_limit="512Mi"),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["resources"]["cpu_limit"] == cpu_limit
    assert body["resources"]["memory_limit"] == "512Mi"
    expected_cpu_req = body["resources"]["cpu_request"]

    svc_dir = Path(os.environ["ATLASIDP_OUTPUT_BASE"]) / svc

    k8s_deploy = yaml.safe_load((svc_dir / "k8s" / "deployment.yaml").read_text(encoding="utf-8"))
    k8s_res = k8s_deploy["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert k8s_res["limits"]["cpu"] == cpu_limit
    assert k8s_res["requests"]["cpu"] == expected_cpu_req

    helm_vals = yaml.safe_load((svc_dir / "helm" / "mlops" / "values.yaml").read_text(encoding="utf-8"))
    assert helm_vals["resources"]["limits"]["cpu"] == cpu_limit
    assert helm_vals["resources"]["requests"]["cpu"] == expected_cpu_req

    rendered_deploy = _helm_render_deployment(svc_dir / "helm" / "mlops", svc)
    rendered_res = rendered_deploy["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert rendered_res["limits"]["cpu"] == cpu_limit
    assert rendered_res["requests"]["cpu"] == expected_cpu_req

    catalog = yaml.safe_load((svc_dir / "catalog-info.yaml").read_text(encoding="utf-8"))
    annotations = catalog["metadata"]["annotations"]
    assert annotations["atlasidp.io/cpu-limit"] == cpu_limit
    assert annotations["atlasidp.io/cpu-request"] == expected_cpu_req


@pytest.mark.parametrize(
    "bad_cpu",
    [
        "999999cores",
        "-1",
        "0",
        "0m",
        "abc",
        "1.5cores",
        "",
        " 500m",
        "500m ",
        "500m;id",
        "0.5m",
        "50m",
        "5",
        "1e3",
        "+500m",
    ],
)
def test_scaffold_rejects_invalid_cpu_limits_with_400(bad_cpu: str) -> None:
    client = TestClient(portal_server.app)
    res = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload("invalid-cpu-svc", cpu_limit=bad_cpu, memory_limit="512Mi"),
    )
    assert res.status_code == 400, f"Expected 400 for cpu_limit={bad_cpu!r}, got {res.status_code}: {res.text}"
    assert "cpu" in res.json()["detail"].lower()


@pytest.mark.parametrize("memory_limit", ["128Mi", "256Mi", "512Mi", "1Gi", "2Gi", "8Gi"])
def test_scaffold_valid_memory_limits_propagate_everywhere(memory_limit: str) -> None:
    svc = f"mem-{memory_limit.lower()}-svc"
    client = TestClient(portal_server.app)
    res = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload(svc, cpu_limit="500m", memory_limit=memory_limit),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["resources"]["memory_limit"] == memory_limit
    expected_mem_req = body["resources"]["memory_request"]

    svc_dir = Path(os.environ["ATLASIDP_OUTPUT_BASE"]) / svc

    k8s_deploy = yaml.safe_load((svc_dir / "k8s" / "deployment.yaml").read_text(encoding="utf-8"))
    k8s_res = k8s_deploy["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert k8s_res["limits"]["memory"] == memory_limit
    assert k8s_res["requests"]["memory"] == expected_mem_req

    helm_vals = yaml.safe_load((svc_dir / "helm" / "mlops" / "values.yaml").read_text(encoding="utf-8"))
    assert helm_vals["resources"]["limits"]["memory"] == memory_limit
    assert helm_vals["resources"]["requests"]["memory"] == expected_mem_req

    rendered_deploy = _helm_render_deployment(svc_dir / "helm" / "mlops", svc)
    rendered_res = rendered_deploy["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert rendered_res["limits"]["memory"] == memory_limit
    assert rendered_res["requests"]["memory"] == expected_mem_req

    catalog = yaml.safe_load((svc_dir / "catalog-info.yaml").read_text(encoding="utf-8"))
    annotations = catalog["metadata"]["annotations"]
    assert annotations["atlasidp.io/memory-limit"] == memory_limit
    assert annotations["atlasidp.io/memory-request"] == expected_mem_req


@pytest.mark.parametrize(
    "bad_memory",
    [
        "999999GB",
        "-512Mi",
        "0Mi",
        "abc",
        "512",
        "512MB",
        "128mi",
        "",
        "512Mi ",
        "512Mi$()",
        "64Mi",
        "9Gi",
        "512Ki",
    ],
)
def test_scaffold_rejects_invalid_memory_limits_with_400(bad_memory: str) -> None:
    client = TestClient(portal_server.app)
    res = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload("invalid-mem-svc", cpu_limit="500m", memory_limit=bad_memory),
    )
    assert res.status_code == 400, (
        f"Expected 400 for memory_limit={bad_memory!r}, got {res.status_code}: {res.text}"
    )
    assert "memory" in res.json()["detail"].lower()


def test_scaffold_applies_documented_defaults_when_fields_omitted() -> None:
    svc = "default-limits-svc"
    client = TestClient(portal_server.app)
    res = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload(svc),
    )
    assert res.status_code == 200, res.text
    assert res.json()["resources"] == {
        "cpu_request": "250m",
        "memory_request": "256Mi",
        "cpu_limit": "500m",
        "memory_limit": "512Mi",
    }

    svc_dir = Path(os.environ["ATLASIDP_OUTPUT_BASE"]) / svc
    rendered_deploy = _helm_render_deployment(svc_dir / "helm" / "mlops", svc)
    rendered_res = rendered_deploy["spec"]["template"]["spec"]["containers"][0]["resources"]
    assert rendered_res == {
        "requests": {"cpu": "250m", "memory": "256Mi"},
        "limits": {"cpu": "500m", "memory": "512Mi"},
    }


def test_scaffold_explicit_requests_and_cross_validation() -> None:
    svc = "explicit-req-svc"
    client = TestClient(portal_server.app)
    ok = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload(
            svc,
            cpu_request="250m",
            cpu_limit="2",
            memory_request="256Mi",
            memory_limit="2Gi",
        ),
    )
    assert ok.status_code == 200, ok.text
    svc_dir = Path(os.environ["ATLASIDP_OUTPUT_BASE"]) / svc
    rendered_deploy = _helm_render_deployment(svc_dir / "helm" / "mlops", svc)
    assert rendered_deploy["spec"]["template"]["spec"]["containers"][0]["resources"] == {
        "requests": {"cpu": "250m", "memory": "256Mi"},
        "limits": {"cpu": "2", "memory": "2Gi"},
    }

    bad_cpu_req = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload("req-exceeds-cpu", cpu_request="1500m", cpu_limit="1"),
    )
    assert bad_cpu_req.status_code == 400

    bad_mem_req = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload("req-exceeds-mem", memory_request="2Gi", memory_limit="1Gi"),
    )
    assert bad_mem_req.status_code == 400

    empty_req = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload("empty-cpu-req", cpu_request=""),
    )
    assert empty_req.status_code == 400


def test_scaffold_configurable_bounds_and_high_resource_quota_scaling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    svc = "high-quota-prod-svc"
    client = TestClient(portal_server.app)
    res = client.post(
        "/api/scaffold",
        headers=ADMIN_HEADERS,
        data=_base_payload(
            svc,
            environment="production",
            cpu_limit="4",
            memory_limit="8Gi",
        ),
    )
    assert res.status_code == 200, res.text
    svc_dir = Path(os.environ["ATLASIDP_OUTPUT_BASE"]) / svc

    for yaml_path in svc_dir.rglob("*.y*ml"):
        if "templates" in yaml_path.parts:
            continue
        list(yaml.safe_load_all(yaml_path.read_text(encoding="utf-8")))

    quota = yaml.safe_load((svc_dir / "k8s" / "resourcequota.yaml").read_text(encoding="utf-8"))
    hard = quota["spec"]["hard"]
    assert int(hard["limits.cpu"].rstrip("m")) >= 16000
    assert int(hard["limits.memory"].rstrip("Mi")) >= 32768

    monkeypatch.setenv("ATLASIDP_MAX_CPU_MILLICORES", "8000")
    monkeypatch.setenv("ATLASIDP_MAX_MEMORY_MIB", "16384")
    raised = client.post(
        "/api/scaffold",
        headers=AUTH_HEADERS,
        data=_base_payload("raised-bounds-svc", cpu_limit="8", memory_limit="16Gi"),
    )
    assert raised.status_code == 200, raised.text


def test_backstage_template_declares_and_forwards_resource_limits() -> None:
    tpl = yaml.safe_load(TEMPLATE_YAML.read_text(encoding="utf-8"))
    props = {}
    for step_params in tpl["spec"]["parameters"]:
        props.update(step_params.get("properties", {}))

    for key in ("cpu_limit", "memory_limit", "cpu_request", "memory_request"):
        assert key in props, f"Missing {key} parameter in {TEMPLATE_YAML}"
        assert props[key].get("description")
        assert props[key].get("pattern")

    assert props["cpu_limit"]["default"] == "500m"
    assert props["memory_limit"]["default"] == "512Mi"

    cpu_re = re.compile(props["cpu_limit"]["pattern"])
    for valid_cpu in ("100m", "250m", "500m", "1000m", "1", "2", "4"):
        assert cpu_re.match(valid_cpu), f"Template pattern rejected valid CPU {valid_cpu}"
    for invalid_cpu in ("999999cores", "-1", "abc", "1.5cores"):
        assert not cpu_re.match(invalid_cpu), f"Template pattern accepted invalid CPU {invalid_cpu}"

    mem_re = re.compile(props["memory_limit"]["pattern"])
    for valid_mem in ("128Mi", "256Mi", "512Mi", "1Gi", "2Gi", "8Gi"):
        assert mem_re.match(valid_mem), f"Template pattern rejected valid memory {valid_mem}"
    for invalid_mem in ("999999GB", "-512Mi", "abc", "512", "512MB"):
        assert not mem_re.match(invalid_mem), f"Template pattern accepted invalid memory {invalid_mem}"

    fetch_values = tpl["spec"]["steps"][0]["input"]["values"]
    for key in ("cpu_limit", "memory_limit", "cpu_request", "memory_request"):
        assert key in fetch_values, f"steps[0].input.values missing {key}"
