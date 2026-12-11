# PROJECT_STATUS.md — AtlasIDP Live Engineering Tracker

**Last Updated**: 2026-12-11T08:02:00+05:30  
**Current Phase**: UAT Audit Fixes & Always-Free AWS Lambda Sync Complete (Zero-Cost Code/API/Security/GitOps/CI Complete; Paid Multi-Region AWS EKS/Aurora/FIS Remains `NOT EXECUTED / BLOCKED`)  
**Live AWS Public Endpoint (Sydney Lambda)**: https://wquifgncqob3xodilpqtctenve0jqvkf.lambda-url.ap-southeast-2.on.aws/  
**Live Portal & MLOps API (Vercel)**: https://atlasidp-dhinak0210-pixels-projects.vercel.app  
**Live Portfolio Site (GitHub Pages)**: https://dhinak0210-pixel.github.io/multi-region-internal-developer-platform/  
**Public Repository**: https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform

---

## 1. Quality Gate & Enterprise Gap Status

| Gate / Scope | Owner Roles | Status | Verification Evidence / Blocker |
| :--- | :--- | :--- | :--- |
| **Gap 1 — Landing Zone & Governance IaC** | AWS Landing Zone + Terraform + DevSecOps | **LOCAL IaC VERIFIED / AWS LIVE BLOCKED** | `8` Landing Zone modules + `versions.tf`/`README.md` across `7` workload modules + hardened `security/scp/*.json` + `docs/security/landing-zone-validation.md`. Live Org (`o-ztyi3a32qf`) / SCP changes blocked by member account (`319698060219`, Mgmt `896329383775`, SCP `p-1gyd30e0`). |
| **Gap 2 — Self-Service Portal, Auth & Security Hardening** | Backstage + FastAPI + DevSecOps + QA | **VERIFIED LOCALLY & ON LIVE LAMBDA** | Fixed `init_git=true` HTTP 500 without `~/.gitconfig`, added `409 Conflict` duplicate guard (`overwrite=true` override), explicit CORS allowlist, sliding-window rate limiting (`429`), optional Bearer/API-key + RBAC (`401`/`403`), mobile viewport/CSS, dynamic `PORTAL_ENV` healthcheck, and redeployed `atlasidp-portal-api` in `ap-southeast-2`. |
| **Gap 3 — GitOps, K8s Hardening, CI & Dry-Run Parity** | SRE + K8s + GitOps + QA | **LOCAL IaC & MANIFESTS VERIFIED / AWS LIVE BLOCKED** | Unified `mlops-production` namespace across Argo Rollouts/alerts/dashboards, added `mlops-inference-api-stable`, `mlops-inference-api-canary`, `mlops-inference-ingress`, plus `NetworkPolicy`/`PDB`/`HPA`, root `pytest.ini`, expanded CI (`pytest tests/`, Helm lint/template, Kustomize, optional Lambda sync), fixed `dr-failover.sh --dry-run` without `aws` CLI, removed all `file:///` doc URIs. Live AWS EKS/Aurora/FIS remains `NOT EXECUTED / BLOCKED` (`p-1gyd30e0` + unapproved spend). |

---

## 2. Verified Checks Log

| Check | Outcome | Observed Evidence |
| :--- | :--- | :--- |
| Ruff (`main.py`, `app`, `portal`, `tests`) | **PASSED** | `All checks passed!` |
| Pytest (`pytest` root `35` + `mlops-service` `4`) | **PASSED (`39/39`)** | Covers no-`~/.gitconfig` scaffold, `409 Conflict`, Bearer/RBAC (`401`/`403`), rate limit (`429`), CORS allow/deny, mobile HTML, Rollout services/ingress/hardening, `dr-failover.sh --dry-run` without AWS CLI, zero `file:///` leaks, `teardown.sh` guards. |
| Terraform `fmt` & Validate / Checkov | **PASSED (`exit 0`)** | `16` modules + `9` examples + `5` envs + `3` `platform/terraform/*` validated; Checkov `881` passed (`16/16` hard-fail green). |
| Trivy FS (`misconfig` & `secret`) | **PASSED** | `0` secrets repo-wide; `0` CRITICAL/HIGH findings in `applications/mlops-service/k8s` (`5` files), `gitops` (`10` files), `infrastructure`, `platform/terraform`. |
| Helm Lint/Render & Kustomize | **PASSED** | `1 chart(s) linted, 0 failed`; `helm template` + `mumbai`/`sydney` overlays clean. |
| Live AWS Lambda (`ap-southeast-2`) | **UPDATED & VERIFIED** | `terraform apply` updated `atlasidp-portal-api` (`0 added, 1 changed, 0 destroyed`); OpenAPI includes `/api/scaffold/download/{service_name}.zip`, `healthcheck` reports `"aws-lambda"`, CORS allow/deny verified, live 25-file scaffold + `200 OK` ZIP download verified. |
