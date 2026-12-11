# AtlasIDP Production Readiness — Verification & Test Report

- **Date**: 2026-12-11
- **Spend Incurred**: \$0.00 additional AWS spend (no EKS, Aurora, or Terraform apply/destroy executed)
- **Scope**: Zero-Cost Production Readiness Upgrade (Tasks 1–5)

## 1. Automated Python & Governance Suites

| Suite | Command | Result | Scope Covered |
| :--- | :--- | :---: | :--- |
| Ruff Static Lint | `ruff check main.py platform/backstage/portal/ tests/` | **PASS** (0 errors) | Portal, OIDC auth, live catalog, and all test modules |
| Root Portal, Auth, Live Catalog, Scaffold & Governance | `.venv/bin/pytest -v` | **PASS** (`47/47`) | OIDC JWT/PKCE, RBAC, production fail-closed guarantees, forged/expired cookie resistance, secret redaction, CORS/Dockerfile/Kyverno hardening, live catalog (`LIVE`/`STALE`/`UNAVAILABLE`/`STATIC`/timeout), Terraform scaffolding, DR/teardown scripts |
| MLOps Inference Microservice | `(cd applications/mlops-service && ../../.venv/bin/pytest -v)` | **PASS** (`4/4`) | `/health`, `/ready`, `/predict`, Prometheus `/metrics` |
| Kind/Keycloak/GitOps Script Validation | `bash -n scripts/*.sh platform/backstage/keycloak/*.sh` | **PASS** | Shell syntax, `atlasidp-realm.json` secret-free PKCE checks, Argo CD HPA `ignoreDifferences`, `ServiceAccount` checks |
| Terraform Formatting | `hashicorp/terraform:1.11 fmt -check -recursive infrastructure/ platform/terraform/` | **PASS** | All Terraform modules and environment stacks cleanly formatted |

## 2. Live Keycloak OIDC Integration Evidence (`docker compose --profile oidc`)

Verified against live container `quay.io/keycloak/keycloak:26.1` (`Keycloak 26.1.5`) importing [`atlasidp-realm.json`](../../platform/backstage/keycloak/atlasidp-realm.json) and users bootstrapped cleanly via Admin REST API ([`bootstrap-users.sh`](../../platform/backstage/keycloak/bootstrap-users.sh)):

```text
Provisioned user=alice-dev roles=developer
Provisioned user=bob-admin roles=platform-admin,developer
Provisioned user=viewer-ro roles=viewer
LIVE_KC_HEALTHCHECK: {'status': 'ok', 'portal': 'atlasidp-local', 'environment': 'atlasidp-local', 'auth_mode': 'oidc-enforced', 'production_mode': False, 'oidc_configured': True}
LIVE_KC_LOGIN_REDIRECT: 302 http://127.0.0.1:8080/realms/atlasidp/protocol/openid-connect/auth
LIVE_KC_AUTHORIZE_PAGE_HTTP: 200 has_kc_form: True
LIVE_KC_ME_VIEWER: {'subject': 'viewer-ro', 'roles': [..., 'viewer'], 'auth_type': 'oidc-jwt'}
LIVE_KC_ME_DEV: {'subject': 'alice-dev', 'roles': [..., 'developer'], 'auth_type': 'oidc-jwt'}
LIVE_KC_ME_ADMIN: {'subject': 'bob-admin', 'roles': [..., 'developer', ..., 'platform-admin'], 'auth_type': 'oidc-jwt'}
LIVE_KC_PROD_SCAFFOLD: {'status': 'created', 'actor': 'bob-admin', 'files_created': 25}
LIVE_KC_LOGOUT: 200 {'authenticated': False, 'logged_out': True}
```

- Verified anonymous requests to `/predict` (`401`) and `/api/scaffold` (`401`) and forged JWTs (`401`) were rejected against live Keycloak configuration.
- Verified `viewer-ro` was rejected (`403`) on `/predict`; `alice-dev` succeeded on `/predict` and `staging` scaffolding (`200`) and was rejected (`403`) on `production` scaffolding; `bob-admin` succeeded on `production` scaffolding (`200`).
- Container stopped cleanly via `docker compose --profile oidc down --remove-orphans` after verification.

## 3. Live Developer Catalog Integration Evidence

Verified in two complementary modes:
1. **Local Multi-Endpoint Integration Server** (`tests/test_live_catalog.py`): Tested against live HTTP handlers simulating Argo CD, Kubernetes, Argo Rollouts, and Prometheus across `LIVE`, `STALE`, `HTTP 500` (`UNAVAILABLE`), `?strict=true` (`503`), and `0.2s` timeout (`TIMEOUT`) scenarios, plus unconfigured `STATIC` fallback metadata without fabricated live status.
2. **Real Kind Cluster Backends** (`./scripts/kind-deploy-test.sh` Stage `[6/6]`): Queried live `argocd-server`, `kube-apiserver` (via `kubectl proxy`), and `prometheus-operated` from `GET /api/catalog`:
   - `catalog_state`: `LIVE`
   - `argocd`: `LIVE` (`application_count: 1`, `sync_status: Synced`)
   - `kubernetes`: `LIVE` (`namespace: mlops-production`, `pod_count: 4`, `ready_pods: 4`)
   - `argo_rollouts`: `LIVE` (`rollout_count: 1`, `rollout_phase: Healthy`)
   - `prometheus`: `LIVE` (`request_rate_rps: 0.9322`, `error_rate_pct: 0.0`, `availability_pct: 100.0`, `p95_latency_ms: 4.75`)

## 4. Real Local Kind Kubernetes Verification (`./scripts/kind-up.sh` + `./scripts/kind-deploy-test.sh` + `./scripts/kind-down.sh`)

- **Helm (`mlops-helm-test`)**: Lint (`0` failed), template, live deploy, pod readiness, `/health` (`200`), `/ready` (`200`), `/metrics` (`200`), `runAsNonRoot=true`, `readOnlyRootFilesystem=true`, `cpuLimit=500m`.
- **Kyverno & PodSecurity (`kyverno-test`)**: Denied `non-compliant-test-pod.yaml` (`PodSecurity restricted:latest`), denied unapproved `nginx:latest` via `ValidatingPolicy/restrict-image-registry-and-tag`, denied incomplete `ResourceQuota` via `ValidatingPolicy/require-namespace-quota`, admitted `compliant-test-pod.yaml` to `1/1 Running Ready`.
- **Argo CD + HPA + Rollouts (`mlops-production`)**: Converged cleanly to `Synced` and `Healthy` with `4/4` Rollout pods (`1/1 Running`). Canary deployment (`v1.4.3`) paused cleanly at `canaryWeight=20`; injected failing canary `v9.9.9-broken` left stable service returning `200 OK`; rollback to `v1.4.2` converged to `phase=Healthy`, `readyReplicas=4`, `nonStablePods=0`.
- **Teardown**: `./scripts/kind-down.sh` deleted cluster `atlasidp-prod-readiness` cleanly (`No kind clusters found`).

## 5. AWS-Only Items Not Executed (By Budget Constraint)

The following AWS cloud checks remain **NOT EXECUTED** in this zero-cost run because paid AWS provisioning (`EKS`, `Aurora`, `NAT Gateway`, `FIS`, `terraform apply`) was explicitly excluded:
- Live Amazon EKS deployment across `ap-south-1` and `ap-southeast-2`
- Live AWS Load Balancer Controller (`Ingress` ALB hostname reconciliation)
- Live AWS Organizations / SCP attachment verification (including lifting parent SCP `p-1gyd30e0` in `ap-south-1`)
- Live Route 53 failover, Aurora Global DB promotion, S3/ECR CRR lag, and AWS FIS game-day fault injection (`FIS-01`–`FIS-05`)
- Note: Interactive browser screenshot evidence was not captured (`playwright`/`chrome` headless UI walkthrough omitted; Keycloak HTTP authorize form, redirects, cookies, and API endpoints were verified directly over HTTP/ASGI).
