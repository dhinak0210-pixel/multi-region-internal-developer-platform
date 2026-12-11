# AtlasIDP Live Developer Catalog Architecture

`GET /api/catalog` and `GET /api/catalog/{entity_name}` (implemented in [`platform/backstage/portal/live_catalog.py`](../../platform/backstage/portal/live_catalog.py) and served by [`platform/backstage/portal/server.py`](../../platform/backstage/portal/server.py)) enrich Backstage YAML metadata with concurrent, timeout-bounded queries against real runtime platform APIs.

Static YAML (`platform/backstage/catalog-entities.yaml`, `applications/mlops-service/catalog-info.yaml`, and scaffolded `catalog-info.yaml` files) is used strictly for fallback ownership, description, and environment metadata—**never** to fabricate live deployment status.

## 1. Freshness & Status State Classification

Every backend probe and workload entity resolves explicitly to one of four canonical states:

| State | Meaning | When Assigned |
| :--- | :--- | :--- |
| `LIVE` | Fresh runtime data verified from live platform API | HTTP `200`, valid JSON payload, matching workload/series present, and sample/reconciliation age `<= ATLASIDP_CATALOG_STALE_SECONDS` |
| `STALE` | Reachable API reported aged telemetry or empty metric vector | Argo CD `reconciledAt` or Prometheus sample timestamp older than `ATLASIDP_CATALOG_STALE_SECONDS`, or Prometheus returned an empty vector / no workloads in target namespace |
| `UNAVAILABLE` | Integration unconfigured or unreachable | Env URL unset (`NOT_CONFIGURED`), connection refused (`CONNECTION_ERROR`), exceeded timeout (`TIMEOUT`), non-2xx HTTP (`HTTP_ERROR`), or no deployed workload matches component (`NOT_DEPLOYED`) |
| `STATIC` | Static YAML catalog metadata only | Non-workload Backstage entities (`Domain`, `System`, `Group`, `Template`) or overall catalog mode when zero live integrations are configured |

## 2. Backend Integrations & Environment Variables

All four integrations run concurrently in a bounded thread pool (`max_workers=4`) so one hung dependency does not block the portal response. Internal hostnames (`127.0.0.1`, `localhost`, `.svc`, `.cluster.local`, `.internal`) automatically bypass outbound HTTP proxies so internal cluster tokens never route through third-party proxies.

| Integration | Environment Variables | Endpoints Queried | Key Fields Surfaced |
| :--- | :--- | :--- | :--- |
| Argo CD API | `ARGOCD_API_URL`, `ARGOCD_TOKEN`, `ARGOCD_CA_CERT` | `GET /api/v1/applications` | `sync_status`, `health_status`, `revision`, `reconciled_at` |
| Kubernetes API | `KUBERNETES_API_URL` (or in-cluster `KUBERNETES_SERVICE_HOST` SA), `K8S_BEARER_TOKEN` / `K8S_TOKEN_FILE`, `ATLASIDP_K8S_NAMESPACE` | `GET /apis/apps/v1/namespaces/{ns}/deployments`, `GET /api/v1/namespaces/{ns}/pods` | `desired_replicas`, `ready_replicas`, `pods_total`, `pods_ready`, `pod_phases` |
| Argo Rollouts API | `ARGO_ROLLOUTS_API_URL` or fallback `KUBERNETES_API_URL` CRD | `GET /apis/argoproj.io/v1alpha1/namespaces/{ns}/rollouts` or `/api/v1/rollouts/{ns}` | `phase`, `current_step_index`, `canary_weight`, `stable_rs` |
| Prometheus API | `PROMETHEUS_URL`, `PROMETHEUS_TOKEN`, `PROMETHEUS_CA_CERT` | `GET /api/v1/query` | `request_rate_rps`, `error_rate_pct`, `availability_pct`, `p95_latency_ms` |

## 3. Resilience, Timeouts & Credential Protection

- **Strict Timeouts**: `ATLASIDP_CATALOG_TIMEOUT_SECONDS` (default `2.5`s, bounded `[0.2, 15.0]`s). Timeout failures classify immediately as `UNAVAILABLE` (`code: "TIMEOUT"`).
- **Stale Window**: `ATLASIDP_CATALOG_STALE_SECONDS` (default `300`s).
- **Strict Failure Mode**: `GET /api/catalog?strict=true` returns HTTP `503 Service Unavailable` when configured integrations exist and all of them fail/are `UNAVAILABLE`.
- **Credential Redaction**: Error sanitizers scrub URL userinfo (`https://user:pass@`), `Bearer <token>` substrings, and configured token values (`ARGOCD_TOKEN`, `K8S_BEARER_TOKEN`, `PROMETHEUS_TOKEN`) before returning diagnostic error fields. Tokens and headers are never serialized into JSON responses.
