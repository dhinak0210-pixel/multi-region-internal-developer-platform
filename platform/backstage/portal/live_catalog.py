"""Live developer catalog integrations for AtlasIDP.

Connects to real configured platform backends with strict timeouts,
credential protection, and explicit freshness classification:
- `LIVE`: Fresh telemetry/status from reachable platform API(s).
- `STALE`: Reachable API returned stale timestamps or empty metric series.
- `UNAVAILABLE`: Backend is unconfigured, unreachable, timed out, or errored.
- `STATIC`: Backstage YAML fallback/static catalog metadata only.

Integrations:
- Argo CD API (`/api/v1/applications`)
- Kubernetes API (`/apis/apps/v1/namespaces/{ns}/deployments`, `/api/v1/namespaces/{ns}/pods`)
- Argo Rollouts API (`argoproj.io/v1alpha1` Rollouts or Argo Rollouts Server API)
- Prometheus API (`/api/v1/query`)
"""

from __future__ import annotations

import concurrent.futures
import json
import math
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
CATALOG_ENTITIES_PATH = REPO_ROOT / "platform" / "backstage" / "catalog-entities.yaml"
REF_COMPONENT_PATH = REPO_ROOT / "applications" / "mlops-service" / "catalog-info.yaml"
DEFAULT_OUTPUT_BASE = REPO_ROOT / "generated-services"
CLOUD_OUTPUT_BASE = Path("/tmp/atlasidp-generated-services")

STATE_LIVE = "LIVE"
STATE_STALE = "STALE"
STATE_UNAVAILABLE = "UNAVAILABLE"
STATE_STATIC = "STATIC"

_USERINFO_RE = re.compile(r"(https?://)[^/@\s]+@")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_iso_age_seconds(timestamp_str: str | None) -> float | None:
    if not timestamp_str or not isinstance(timestamp_str, str):
        return None
    normalized = timestamp_str.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return max(0.0, (datetime.now(UTC) - parsed).total_seconds())


def _is_production_mode() -> bool:
    for var in ("ENVIRONMENT", "ATLASIDP_ENVIRONMENT", "PORTAL_ENV", "VERCEL_ENV"):
        if os.getenv(var, "").strip().lower() in {"production", "prod"}:
            return True
    return os.getenv("ATLASIDP_PRODUCTION", "").strip().lower() in {"true", "1", "yes", "on"}


def _timeout_seconds() -> float:
    try:
        return min(15.0, max(0.2, float(os.getenv("ATLASIDP_CATALOG_TIMEOUT_SECONDS", "2.5"))))
    except ValueError:
        return 2.5


def _stale_threshold_seconds() -> float:
    try:
        return max(5.0, float(os.getenv("ATLASIDP_CATALOG_STALE_SECONDS", "300")))
    except ValueError:
        return 300.0


def _target_namespace() -> str:
    return (
        os.getenv("ATLASIDP_K8S_NAMESPACE", "").strip()
        or os.getenv("K8S_NAMESPACE", "").strip()
        or "mlops-production"
    )


def _sanitize_error(message: str, secrets: list[str] | None = None) -> str:
    """Strip credentials, userinfo, and bearer tokens from diagnostic messages."""
    cleaned = _USERINFO_RE.sub(r"\1***@", str(message))
    cleaned = _BEARER_RE.sub(r"\1[REDACTED]", cleaned)
    for secret in secrets or []:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned[:240]


def _safe_endpoint_label(url: str) -> str:
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
        return f"{parts.scheme}://{host}{port}{parts.path}".rstrip("/")
    except ValueError:
        return "<invalid-url>"


def _build_ssl_context(ca_path: str | None, insecure_env: str) -> ssl.SSLContext:
    if ca_path and Path(ca_path).is_file():
        return ssl.create_default_context(cafile=ca_path)
    ctx = ssl.create_default_context()
    insecure = os.getenv(insecure_env, "").strip().lower() in {"true", "1", "yes", "on"}
    if insecure and not _is_production_mode():
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _is_internal_host(host: str | None) -> bool:
    if not host:
        return False
    lowered = host.lower().strip("[]")
    return (
        lowered in {"127.0.0.1", "localhost", "::1"}
        or "." not in lowered
        or lowered.endswith((".local", ".internal", ".svc", ".cluster.local"))
        or lowered.startswith(("10.", "192.168.", "172.16.", "172.17.", "172.18."))
    )


def _http_get_json(
    url: str,
    *,
    token: str | None = None,
    ca_path: str | None = None,
    insecure_env: str = "ATLASIDP_INSECURE_SKIP_TLS",
    timeout: float = 2.5,
) -> dict[str, Any]:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid integration URL scheme (expected http or https)")

    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers, method="GET")
    handlers: list[Any] = []
    if _is_internal_host(parsed.hostname):
        handlers.append(urllib.request.ProxyHandler({}))
    if parsed.scheme == "https":
        handlers.append(urllib.request.HTTPSHandler(context=_build_ssl_context(ca_path, insecure_env)))
    opener = urllib.request.build_opener(*handlers)
    secrets = [token] if token else []
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            parsed_json = json.loads(raw)
            if not isinstance(parsed_json, dict):
                raise TypeError("Expected JSON object response")
            return parsed_json
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise TimeoutError(f"Request timed out after {timeout:.1f}s") from exc
        raise ConnectionError(_sanitize_error(f"Connection failed: {reason}", secrets)) from exc
    except TimeoutError as exc:
        raise TimeoutError(f"Request timed out after {timeout:.1f}s") from exc


def _classify_exception(exc: Exception, secrets: list[str] | None = None) -> dict[str, Any]:
    if isinstance(exc, TimeoutError):
        code = "TIMEOUT"
    elif isinstance(exc, ConnectionError):
        code = "CONNECTION_ERROR"
    elif isinstance(exc, (json.JSONDecodeError, ValueError)):
        code = "INVALID_RESPONSE"
    elif str(exc).startswith("HTTP "):
        code = "HTTP_ERROR"
    else:
        code = "UNAVAILABLE"
    return {
        "code": code,
        "message": _sanitize_error(str(exc), secrets),
    }


def _read_k8s_config() -> tuple[str, str, str | None]:
    explicit_url = (os.getenv("KUBERNETES_API_URL") or os.getenv("KUBE_API_URL") or "").strip().rstrip("/")
    token = os.getenv("K8S_BEARER_TOKEN", "").strip()
    token_file = os.getenv("K8S_TOKEN_FILE", "").strip()
    ca_cert = os.getenv("K8S_CA_CERT", "").strip() or None

    if not explicit_url and os.getenv("KUBERNETES_SERVICE_HOST"):
        host = os.getenv("KUBERNETES_SERVICE_HOST", "")
        port = os.getenv("KUBERNETES_SERVICE_PORT", "443")
        incluster_tok = Path("/var/run/secrets/kubernetes.io/serviceaccount/token")
        incluster_ca = Path("/var/run/secrets/kubernetes.io/serviceaccount/ca.crt")
        if incluster_tok.is_file():
            explicit_url = f"https://{host}:{port}"
            token = incluster_tok.read_text(encoding="utf-8").strip()
            if not ca_cert and incluster_ca.is_file():
                ca_cert = str(incluster_ca)

    if not token and token_file and Path(token_file).is_file():
        token = Path(token_file).read_text(encoding="utf-8").strip()
    return explicit_url, token, ca_cert


def _query_argocd(timeout: float, stale_seconds: float) -> dict[str, Any]:
    base_url = os.getenv("ARGOCD_API_URL", "").strip().rstrip("/")
    token = os.getenv("ARGOCD_TOKEN", "").strip()
    ca_cert = os.getenv("ARGOCD_CA_CERT", "").strip() or None
    fetched_at = _utc_now_iso()

    if not base_url:
        return {
            "source": "argocd",
            "state": STATE_UNAVAILABLE,
            "configured": False,
            "fetched_at": fetched_at,
            "data": {},
            "applications": {},
            "error": {"code": "NOT_CONFIGURED", "message": "ARGOCD_API_URL is not configured."},
        }

    try:
        payload = _http_get_json(
            f"{base_url}/api/v1/applications",
            token=token or None,
            ca_path=ca_cert,
            insecure_env="ARGOCD_INSECURE_SKIP_TLS",
            timeout=timeout,
        )
    except (OSError, RuntimeError, TimeoutError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "source": "argocd",
            "state": STATE_UNAVAILABLE,
            "configured": True,
            "endpoint": _safe_endpoint_label(base_url),
            "fetched_at": fetched_at,
            "data": {},
            "applications": {},
            "error": _classify_exception(exc, [token]),
        }

    items = payload.get("items")
    if not isinstance(items, list):
        items = []

    apps_by_name: dict[str, dict[str, Any]] = {}
    max_age: float | None = None
    for item in items:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        status = item.get("status") or {}
        sync = status.get("sync") or {}
        health = status.get("health") or {}
        app_name = str(meta.get("name", "")).strip()
        if not app_name:
            continue
        reconciled_at = status.get("reconciledAt") or (status.get("operationState") or {}).get("finishedAt")
        age = _parse_iso_age_seconds(reconciled_at)
        if age is not None:
            max_age = age if max_age is None else max(max_age, age)
        apps_by_name[app_name] = {
            "name": app_name,
            "namespace": (item.get("spec") or {}).get("destination", {}).get("namespace"),
            "sync_status": sync.get("status", "Unknown"),
            "health_status": health.get("status", "Unknown"),
            "revision": str(sync.get("revision", ""))[:12] or None,
            "reconciled_at": reconciled_at,
            "age_seconds": round(age, 1) if age is not None else None,
        }

    is_stale = (max_age is not None and max_age > stale_seconds) or (len(apps_by_name) == 0)
    state = STATE_STALE if is_stale else STATE_LIVE
    return {
        "source": "argocd",
        "state": state,
        "configured": True,
        "endpoint": _safe_endpoint_label(base_url),
        "fetched_at": fetched_at,
        "age_seconds": round(max_age, 1) if max_age is not None else None,
        "data": {"application_count": len(apps_by_name)},
        "applications": apps_by_name,
        "error": (
            {"code": "STALE_DATA", "message": f"Argo CD reconciliation age exceeds {int(stale_seconds)}s or no apps matched."}
            if state == STATE_STALE
            else None
        ),
    }


def _query_kubernetes(timeout: float, namespace: str) -> dict[str, Any]:
    k8s_url, token, ca_cert = _read_k8s_config()
    fetched_at = _utc_now_iso()

    if not k8s_url:
        return {
            "source": "kubernetes",
            "state": STATE_UNAVAILABLE,
            "configured": False,
            "fetched_at": fetched_at,
            "data": {},
            "deployments": {},
            "pods": [],
            "error": {"code": "NOT_CONFIGURED", "message": "KUBERNETES_API_URL is not configured."},
        }

    try:
        dep_payload = _http_get_json(
            f"{k8s_url}/apis/apps/v1/namespaces/{urllib.parse.quote(namespace)}/deployments",
            token=token or None,
            ca_path=ca_cert,
            insecure_env="K8S_INSECURE_SKIP_TLS",
            timeout=timeout,
        )
        pod_payload = _http_get_json(
            f"{k8s_url}/api/v1/namespaces/{urllib.parse.quote(namespace)}/pods",
            token=token or None,
            ca_path=ca_cert,
            insecure_env="K8S_INSECURE_SKIP_TLS",
            timeout=timeout,
        )
    except (OSError, RuntimeError, TimeoutError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "source": "kubernetes",
            "state": STATE_UNAVAILABLE,
            "configured": True,
            "endpoint": _safe_endpoint_label(k8s_url),
            "fetched_at": fetched_at,
            "data": {},
            "deployments": {},
            "pods": [],
            "error": _classify_exception(exc, [token]),
        }

    deployments: dict[str, dict[str, Any]] = {}
    for item in dep_payload.get("items") or []:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        spec = item.get("spec") or {}
        status = item.get("status") or {}
        name = str(meta.get("name", "")).strip()
        if not name:
            continue
        deployments[name] = {
            "name": name,
            "namespace": meta.get("namespace", namespace),
            "desired_replicas": int(spec.get("replicas") or 0),
            "ready_replicas": int(status.get("readyReplicas") or 0),
            "available_replicas": int(status.get("availableReplicas") or 0),
        }

    pods: list[dict[str, Any]] = []
    ready_pods = 0
    total_restarts = 0
    for pod in pod_payload.get("items") or []:
        if not isinstance(pod, dict):
            continue
        meta = pod.get("metadata") or {}
        status = pod.get("status") or {}
        c_statuses = status.get("containerStatuses") or []
        is_ready = bool(c_statuses) and all(bool(cs.get("ready")) for cs in c_statuses if isinstance(cs, dict))
        restarts = sum(int(cs.get("restartCount") or 0) for cs in c_statuses if isinstance(cs, dict))
        if is_ready:
            ready_pods += 1
        total_restarts += restarts
        pods.append(
            {
                "name": meta.get("name"),
                "labels": meta.get("labels") or {},
                "phase": status.get("phase", "Unknown"),
                "ready": is_ready,
                "restarts": restarts,
            }
        )

    state = STATE_LIVE if (pods or deployments) else STATE_STALE
    return {
        "source": "kubernetes",
        "state": state,
        "configured": True,
        "endpoint": _safe_endpoint_label(k8s_url),
        "fetched_at": fetched_at,
        "data": {
            "namespace": namespace,
            "deployment_count": len(deployments),
            "pod_count": len(pods),
            "ready_pods": ready_pods,
            "total_restarts": total_restarts,
        },
        "deployments": deployments,
        "pods": pods,
        "error": (
            {"code": "NO_WORKLOADS", "message": f"No deployments or pods reported in namespace '{namespace}'."}
            if state == STATE_STALE
            else None
        ),
    }


def _query_argo_rollouts(timeout: float, namespace: str) -> dict[str, Any]:
    explicit_url = os.getenv("ARGO_ROLLOUTS_API_URL", "").strip().rstrip("/")
    explicit_token = os.getenv("ARGO_ROLLOUTS_TOKEN", "").strip()
    k8s_url, k8s_token, k8s_ca = _read_k8s_config()
    fetched_at = _utc_now_iso()

    if explicit_url:
        endpoint = f"{explicit_url}/api/v1/rollouts/{urllib.parse.quote(namespace)}"
        token = explicit_token
        ca_cert = os.getenv("ARGO_ROLLOUTS_CA_CERT", "").strip() or None
        insecure_env = "ARGO_ROLLOUTS_INSECURE_SKIP_TLS"
        base_label = _safe_endpoint_label(explicit_url)
    elif k8s_url:
        endpoint = f"{k8s_url}/apis/argoproj.io/v1alpha1/namespaces/{urllib.parse.quote(namespace)}/rollouts"
        token = k8s_token
        ca_cert = k8s_ca
        insecure_env = "K8S_INSECURE_SKIP_TLS"
        base_label = _safe_endpoint_label(k8s_url)
    else:
        return {
            "source": "argo_rollouts",
            "state": STATE_UNAVAILABLE,
            "configured": False,
            "fetched_at": fetched_at,
            "data": {},
            "rollouts": {},
            "error": {"code": "NOT_CONFIGURED", "message": "Neither ARGO_ROLLOUTS_API_URL nor KUBERNETES_API_URL is configured."},
        }

    try:
        payload = _http_get_json(
            endpoint,
            token=token or None,
            ca_path=ca_cert,
            insecure_env=insecure_env,
            timeout=timeout,
        )
    except (OSError, RuntimeError, TimeoutError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "source": "argo_rollouts",
            "state": STATE_UNAVAILABLE,
            "configured": True,
            "endpoint": base_label,
            "fetched_at": fetched_at,
            "data": {},
            "rollouts": {},
            "error": _classify_exception(exc, [token]),
        }

    items = payload.get("items") or payload.get("rollouts") or []
    if not isinstance(items, list):
        items = []

    rollouts: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        spec = item.get("spec") or {}
        status = item.get("status") or {}
        name = str(meta.get("name", item.get("name", ""))).strip()
        if not name:
            continue
        canary = status.get("canary") or {}
        weights = canary.get("weights") or {}
        canary_weight = weights.get("canary", {}).get("weight") if isinstance(weights, dict) else None
        rollouts[name] = {
            "name": name,
            "namespace": meta.get("namespace", namespace),
            "phase": status.get("phase", item.get("status", "Unknown")),
            "message": status.get("message") or None,
            "desired_replicas": int(spec.get("replicas") or status.get("replicas") or 0),
            "ready_replicas": int(status.get("readyReplicas") or 0),
            "updated_replicas": int(status.get("updatedReplicas") or 0),
            "current_step_index": status.get("currentStepIndex"),
            "canary_weight": canary_weight,
            "stable_rs": status.get("stableRS"),
            "current_pod_hash": status.get("currentPodHash"),
        }

    state = STATE_LIVE if rollouts else STATE_STALE
    return {
        "source": "argo_rollouts",
        "state": state,
        "configured": True,
        "endpoint": base_label,
        "fetched_at": fetched_at,
        "data": {"rollout_count": len(rollouts)},
        "rollouts": rollouts,
        "error": (
            {"code": "NO_ROLLOUTS", "message": f"No Argo Rollouts resources found in namespace '{namespace}'."}
            if state == STATE_STALE
            else None
        ),
    }


def _prom_instant_query(prom_url: str, query: str, token: str, ca_cert: str | None, timeout: float) -> tuple[float | None, float | None]:
    encoded = urllib.parse.urlencode({"query": query})
    payload = _http_get_json(
        f"{prom_url}/api/v1/query?{encoded}",
        token=token or None,
        ca_path=ca_cert,
        insecure_env="PROMETHEUS_INSECURE_SKIP_TLS",
        timeout=timeout,
    )
    if payload.get("status") != "success":
        raise ValueError("Prometheus query returned non-success status")
    result = (payload.get("data") or {}).get("result") or []
    if not result:
        return None, None
    first = result[0]
    val_pair = first.get("value") if isinstance(first, dict) else None
    if not isinstance(val_pair, list) or len(val_pair) != 2:
        return None, None
    ts = float(val_pair[0])
    val = float(val_pair[1])
    if math.isnan(val) or math.isinf(val):
        val = 0.0
    return ts, val


def _query_prometheus(timeout: float, stale_seconds: float) -> dict[str, Any]:
    prom_url = os.getenv("PROMETHEUS_URL", "").strip().rstrip("/")
    token = os.getenv("PROMETHEUS_TOKEN", "").strip()
    ca_cert = os.getenv("PROMETHEUS_CA_CERT", "").strip() or None
    fetched_at = _utc_now_iso()

    if not prom_url:
        return {
            "source": "prometheus",
            "state": STATE_UNAVAILABLE,
            "configured": False,
            "fetched_at": fetched_at,
            "data": {},
            "error": {"code": "NOT_CONFIGURED", "message": "PROMETHEUS_URL is not configured."},
        }

    queries = {
        "request_rate_rps": "sum(rate(http_requests_total[5m])) or sum(http_requests_total)",
        "error_rate_pct": (
            '100 * ((sum(rate(http_requests_total{status=~"5.."}[5m])) '
            "or (0 * sum(rate(http_requests_total[5m])))) "
            "/ clamp_min(sum(rate(http_requests_total[5m])), 1e-9))"
        ),
        "p95_latency_ms": "1000 * histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le))",
    }

    metrics: dict[str, float | None] = {}
    timestamps: list[float] = []
    try:
        for metric_name, expr in queries.items():
            ts, val = _prom_instant_query(prom_url, expr, token, ca_cert, timeout)
            metrics[metric_name] = round(val, 4) if val is not None else None
            if ts is not None:
                timestamps.append(ts)
    except (OSError, RuntimeError, TimeoutError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "source": "prometheus",
            "state": STATE_UNAVAILABLE,
            "configured": True,
            "endpoint": _safe_endpoint_label(prom_url),
            "fetched_at": fetched_at,
            "data": {},
            "error": _classify_exception(exc, [token]),
        }

    if not timestamps:
        return {
            "source": "prometheus",
            "state": STATE_STALE,
            "configured": True,
            "endpoint": _safe_endpoint_label(prom_url),
            "fetched_at": fetched_at,
            "age_seconds": None,
            "data": {
                "request_rate_rps": None,
                "error_rate_pct": None,
                "availability_pct": None,
                "p95_latency_ms": None,
                "slo_target_availability_pct": 99.9,
            },
            "error": {"code": "STALE_OR_EMPTY_METRICS", "message": "Prometheus returned zero time-series samples."},
        }

    newest_ts = max(timestamps)
    age_seconds = max(0.0, time.time() - newest_ts)
    is_stale = age_seconds > stale_seconds
    err_pct = metrics.get("error_rate_pct")
    availability_pct = round(max(0.0, 100.0 - err_pct), 4) if err_pct is not None else None

    return {
        "source": "prometheus",
        "state": STATE_STALE if is_stale else STATE_LIVE,
        "configured": True,
        "endpoint": _safe_endpoint_label(prom_url),
        "fetched_at": fetched_at,
        "observed_at": datetime.fromtimestamp(newest_ts, tz=UTC).isoformat(),
        "age_seconds": round(age_seconds, 1),
        "data": {
            "request_rate_rps": metrics.get("request_rate_rps"),
            "error_rate_pct": err_pct,
            "availability_pct": availability_pct,
            "p95_latency_ms": metrics.get("p95_latency_ms"),
            "slo_target_availability_pct": 99.9,
        },
        "error": (
            {
                "code": "STALE_METRICS",
                "message": f"Prometheus sample timestamp is {age_seconds:.0f}s old (threshold: {int(stale_seconds)}s).",
            }
            if is_stale
            else None
        ),
    }


def collect_runtime_telemetry() -> dict[str, dict[str, Any]]:
    """Query Argo CD, Kubernetes, Argo Rollouts, and Prometheus concurrently with bounded timeouts."""
    timeout = _timeout_seconds()
    stale_seconds = _stale_threshold_seconds()
    namespace = _target_namespace()

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            "argocd": executor.submit(_query_argocd, timeout, stale_seconds),
            "kubernetes": executor.submit(_query_kubernetes, timeout, namespace),
            "argo_rollouts": executor.submit(_query_argo_rollouts, timeout, namespace),
            "prometheus": executor.submit(_query_prometheus, timeout, stale_seconds),
        }
        return {name: fut.result() for name, fut in futures.items()}


def _get_output_base() -> Path:
    override = os.getenv("ATLASIDP_OUTPUT_BASE")
    if override:
        return Path(override)
    if os.getenv("VERCEL") or os.getenv("RENDER") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return CLOUD_OUTPUT_BASE
    return DEFAULT_OUTPUT_BASE


def load_static_entities() -> list[dict[str, Any]]:
    """Load Backstage catalog entities from YAML files cleanly."""
    entities: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _append_doc(doc: Any, source_label: str) -> None:
        if not isinstance(doc, dict):
            return
        name = str(doc.get("metadata", {}).get("name", ""))
        key = f"{doc.get('kind', '')}:{name}"
        if not name or key in seen_keys:
            return
        seen_keys.add(key)
        copied = dict(doc)
        copied["_static_source"] = source_label
        entities.append(copied)

    if CATALOG_ENTITIES_PATH.exists():
        with CATALOG_ENTITIES_PATH.open("r", encoding="utf-8") as fh:
            for doc in yaml.safe_load_all(fh):
                _append_doc(doc, "platform/backstage/catalog-entities.yaml")
    if REF_COMPONENT_PATH.exists():
        with REF_COMPONENT_PATH.open("r", encoding="utf-8") as fh:
            _append_doc(yaml.safe_load(fh), "applications/mlops-service/catalog-info.yaml")

    search_roots = [DEFAULT_OUTPUT_BASE]
    runtime_base = _get_output_base()
    if runtime_base != DEFAULT_OUTPUT_BASE:
        search_roots.append(runtime_base)
    for base in search_roots:
        if not base.exists():
            continue
        for cat_file in sorted(base.glob("*/catalog-info.yaml")):
            with cat_file.open("r", encoding="utf-8") as fh:
                _append_doc(yaml.safe_load(fh), f"generated/{cat_file.parent.name}/catalog-info.yaml")
    return entities


def _match_argocd_app(entity_name: str, annotations: dict[str, Any], apps: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if not apps:
        return None
    explicit = str(annotations.get("atlasidp.io/argocd-app", "")).strip()
    if explicit and explicit in apps:
        return apps[explicit]
    candidates = [entity_name, f"atlasidp-{entity_name}"]
    if entity_name == "mlops-service":
        candidates.extend(["atlasidp-mlops-kind", "atlasidp-mlops-mumbai-prod", "atlasidp-mlops-sydney-prod", "mlops-inference-api"])
    for candidate in candidates:
        if candidate in apps:
            return apps[candidate]
    for name, app_info in apps.items():
        if entity_name in name:
            return app_info
    return None


def _match_rollout(entity_name: str, annotations: dict[str, Any], rollouts: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if not rollouts:
        return None
    explicit = str(annotations.get("atlasidp.io/rollout-name", "")).strip()
    if explicit and explicit in rollouts:
        return rollouts[explicit]
    candidates = [entity_name, f"{entity_name}-rollout"]
    if entity_name == "mlops-service":
        candidates.extend(["mlops-inference-api", "mlops-service"])
    for candidate in candidates:
        if candidate in rollouts:
            return rollouts[candidate]
    for name, ro in rollouts.items():
        if entity_name in name:
            return ro
    return None


def _match_deployment(entity_name: str, annotations: dict[str, Any], deployments: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if not deployments:
        return None
    explicit = str(annotations.get("atlasidp.io/k8s-deployment", "")).strip()
    if explicit and explicit in deployments:
        return deployments[explicit]
    candidates = [entity_name, f"{entity_name}-mlops"]
    if entity_name == "mlops-service":
        candidates.extend(["mlops-service-mlops", "mlops-inference-api"])
    for candidate in candidates:
        if candidate in deployments:
            return deployments[candidate]
    for name, dep in deployments.items():
        if entity_name in name:
            return dep
    return None


def _compute_entity_state(source_states: list[str], configured_flags: list[bool], matched_flags: list[bool]) -> str:
    configured = [(s, m) for s, cfg, m in zip(source_states, configured_flags, matched_flags) if cfg]
    if not configured:
        return STATE_UNAVAILABLE
    stale_matched = [s for s, m in configured if s == STATE_STALE]
    live_matched = [s for s, m in configured if s == STATE_LIVE and m]
    if stale_matched:
        return STATE_STALE
    if live_matched:
        return STATE_LIVE
    return STATE_UNAVAILABLE


def build_live_catalog() -> dict[str, Any]:
    """Build full Backstage catalog enriched with live integration telemetry and strict state tags."""
    raw_entities = load_static_entities()
    telemetry = collect_runtime_telemetry()

    argocd_raw = telemetry["argocd"]
    k8s_raw = telemetry["kubernetes"]
    rollouts_raw = telemetry["argo_rollouts"]
    prom_raw = telemetry["prometheus"]

    enriched_entities: list[dict[str, Any]] = []
    for raw in raw_entities:
        ent = {k: v for k, v in raw.items() if k != "_static_source"}
        static_source = raw.get("_static_source", "catalog-yaml")
        kind = str(ent.get("kind", ""))
        meta = ent.get("metadata") or {}
        spec = ent.get("spec") or {}
        annotations = meta.get("annotations") or {}
        name = str(meta.get("name", ""))
        owner = str(spec.get("owner", "unassigned"))
        environment = str(
            annotations.get("atlasidp.io/environment")
            or spec.get("lifecycle")
            or ("platform" if kind in {"Domain", "System", "Group"} else "unknown")
        )

        if kind != "Component":
            ent["ownership"] = owner
            ent["environment"] = environment
            ent["metadata_source"] = STATE_STATIC
            ent["status_state"] = STATE_STATIC
            ent["status"] = {
                "state": STATE_STATIC,
                "metadata_source": STATE_STATIC,
                "source_file": static_source,
                "summary": "Static catalog definition (no runtime workload probe applicable).",
            }
            enriched_entities.append(ent)
            continue

        matched_app = _match_argocd_app(name, annotations, argocd_raw.get("applications") or {})
        matched_rollout = _match_rollout(name, annotations, rollouts_raw.get("rollouts") or {})
        matched_deployment = _match_deployment(name, annotations, k8s_raw.get("deployments") or {})

        # Match pods strictly by component name or explicit reference service labels
        all_pods = k8s_raw.get("pods") or []
        allowed_labels = {name}
        if name == "mlops-service":
            allowed_labels.update({"mlops-service", "mlops-inference-api"})
        matching_pods = [
            p
            for p in all_pods
            if (p.get("labels") or {}).get("app") in allowed_labels
            or (p.get("labels") or {}).get("app.kubernetes.io/instance") in allowed_labels
        ]
        if not matching_pods and name == "mlops-service" and matched_deployment is None:
            # In Helm default deploy labels might match release name; only fallback for mlops-service
            matching_pods = [p for p in all_pods if "mlops" in str(p.get("name", ""))]

        pod_ready_count = sum(1 for p in matching_pods if p.get("ready"))
        pod_summary = {
            "total": len(matching_pods),
            "ready": pod_ready_count,
            "phases": {p["phase"] for p in matching_pods if p.get("phase")} if matching_pods else set(),
        }

        argocd_state = (
            argocd_raw["state"]
            if (not argocd_raw["configured"] or argocd_raw["state"] != STATE_LIVE or matched_app is not None)
            else STATE_UNAVAILABLE
        )
        argocd_error = argocd_raw.get("error") or (
            {"code": "NOT_DEPLOYED", "message": f"No Argo CD Application matched component '{name}'."}
            if argocd_raw["configured"] and matched_app is None
            else None
        )

        k8s_matched = bool(matched_deployment is not None or matching_pods)
        k8s_state = (
            k8s_raw["state"]
            if (not k8s_raw["configured"] or k8s_raw["state"] != STATE_LIVE or k8s_matched)
            else STATE_UNAVAILABLE
        )
        k8s_error = k8s_raw.get("error") or (
            {"code": "NOT_DEPLOYED", "message": f"No Kubernetes Deployment or Pods matched component '{name}'."}
            if k8s_raw["configured"] and not k8s_matched
            else None
        )

        ro_state = (
            rollouts_raw["state"]
            if (not rollouts_raw["configured"] or rollouts_raw["state"] != STATE_LIVE or matched_rollout is not None)
            else STATE_UNAVAILABLE
        )
        ro_error = rollouts_raw.get("error") or (
            {"code": "NOT_DEPLOYED", "message": f"No Argo Rollout matched component '{name}'."}
            if rollouts_raw["configured"] and matched_rollout is None
            else None
        )

        entity_integrations = {
            "argocd": {
                "state": argocd_state,
                "sync_status": (matched_app or {}).get("sync_status"),
                "health_status": (matched_app or {}).get("health_status"),
                "reconciled_at": (matched_app or {}).get("reconciled_at"),
                "error": argocd_error,
            },
            "kubernetes": {
                "state": k8s_state,
                "namespace": (matched_deployment or {}).get("namespace") or _target_namespace(),
                "deployment": matched_deployment,
                "pods_total": pod_summary["total"],
                "pods_ready": pod_summary["ready"],
                "pod_phases": sorted(pod_summary["phases"]),
                "error": k8s_error,
            },
            "argo_rollouts": {
                "state": ro_state,
                "rollout": matched_rollout,
                "error": ro_error,
            },
            "prometheus": {
                "state": prom_raw["state"],
                "slo": prom_raw.get("data"),
                "age_seconds": prom_raw.get("age_seconds"),
                "observed_at": prom_raw.get("observed_at"),
                "error": prom_raw.get("error"),
            },
        }

        prom_matched = bool(prom_raw["configured"] and prom_raw["state"] in {STATE_LIVE, STATE_STALE} and (k8s_matched or matched_app or name == "mlops-service"))
        overall_state = _compute_entity_state(
            [argocd_state, k8s_state, ro_state, prom_raw["state"]],
            [
                argocd_raw["configured"],
                k8s_raw["configured"],
                rollouts_raw["configured"],
                prom_raw["configured"] and (k8s_matched or matched_app is not None or name == "mlops-service"),
            ],
            [matched_app is not None, k8s_matched, matched_rollout is not None, prom_matched],
        )

        ent["ownership"] = owner
        ent["environment"] = environment
        ent["metadata_source"] = STATE_STATIC
        ent["status_state"] = overall_state
        ent["integrations"] = entity_integrations
        ent["status"] = {
            "state": overall_state,
            "metadata_source": STATE_STATIC,
            "source_file": static_source,
            "sync_status": (matched_app or {}).get("sync_status") or STATE_UNAVAILABLE,
            "rollout_phase": (matched_rollout or {}).get("phase") or STATE_UNAVAILABLE,
            "pods_ready": f"{pod_summary['ready']}/{pod_summary['total']}" if k8s_matched else STATE_UNAVAILABLE,
            "slo_availability_pct": (prom_raw.get("data") or {}).get("availability_pct"),
            "p95_latency_ms": (prom_raw.get("data") or {}).get("p95_latency_ms"),
        }
        enriched_entities.append(ent)

    integrations_summary = {}
    for key, res in telemetry.items():
        integrations_summary[key] = {
            "state": res["state"],
            "configured": res["configured"],
            "endpoint": res.get("endpoint"),
            "fetched_at": res.get("fetched_at"),
            "observed_at": res.get("observed_at"),
            "age_seconds": res.get("age_seconds"),
            "data": res.get("data"),
            "error": res.get("error"),
        }

    configured_count = sum(1 for res in telemetry.values() if res["configured"])
    live_count = sum(1 for res in telemetry.values() if res["state"] == STATE_LIVE)
    stale_count = sum(1 for res in telemetry.values() if res["state"] == STATE_STALE)
    if configured_count == 0:
        catalog_state = STATE_STATIC
    elif stale_count > 0:
        catalog_state = STATE_STALE
    elif live_count > 0:
        catalog_state = STATE_LIVE
    else:
        catalog_state = STATE_UNAVAILABLE

    return {
        "count": len(enriched_entities),
        "catalog_state": catalog_state,
        "generated_at": _utc_now_iso(),
        "stale_threshold_seconds": _stale_threshold_seconds(),
        "integrations": integrations_summary,
        "entities": enriched_entities,
    }
