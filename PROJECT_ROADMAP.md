# PROJECT_ROADMAP.md — AtlasIDP 11-Phase Build Plan & Multi-Agent Organization

---

## 1. Multi-Agent Engineering Organization

Every phase is executed by specialized roles with strict ownership boundaries and peer verification:

| Agent ID | Role | Primary Ownership |
| :--- | :--- | :--- |
| **Agent 1** | **Principal Architect** | System design, `ARCHITECTURE.md`, `PROJECT_ROADMAP.md`, `PROJECT_STATUS.md`, ADRs, cross-agent conflict resolution |
| **Agent 2** | **AWS Cloud Engineer** | 6-account Organizations/OUs, SCPs, VPC, S3 CRR, ECR CRR, Route 53, CloudTrail, GuardDuty, Security Hub |
| **Agent 3** | **Terraform Engineer** | Reusable modules (`infrastructure/modules/*`), remote state bootstrap, environment stacks, `terraform validate`, Checkov |
| **Agent 4** | **Kubernetes Engineer** | Kind local cluster, EKS infrastructure, namespaces, `ResourceQuota`, Helm charts, Kustomize overlays, probes |
| **Agent 5** | **Platform Engineer** | Backstage (`platform/backstage/`), `create-mlops-service` template & skeleton, catalog entities, GitHub automation |
| **Agent 6** | **DevOps Engineer** | Dockerfiles, `.github/workflows/*` (OIDC, tests, Trivy, Checkov), Argo CD `ApplicationSet`, Argo Rollouts canary |
| **Agent 7** | **DevSecOps Engineer** | Kyverno `ClusterPolicy`, IAM least privilege, STRIDE threat model, `SECURITY.md`, `COMPLIANCE_REPORT.md` |
| **Agent 8** | **SRE Engineer** | Prometheus, Grafana, OpenTelemetry, SLOs, multi-window burn-rate alerts, 5 incident runbooks, DR automation & drills |
| **Agent 9** | **FinOps Engineer** | Mandatory allocation tags, `docs/finops-report.md`, AWS Budgets, pre-deploy cost estimates, idle-resource teardown |
| **Agent 10** | **QA & Release Engineer** | `pytest`, Playwright E2E tests, Terraform/K8s/Helm validation, regression testing, Quality Gate sign-off |

### Coordination & Gate Rules
- Parallel execution is used strictly for disjoint file sets (no two agents edit the same file concurrently).
- No Quality Gate is marked `COMPLETED` without executed verification evidence.
- **Zero-Cost Policy**: All local phases (Phases 1–8 local) run strictly on local Docker, Kind, and open-source tooling. AWS cloud deployments (Phase 9+) require an explicit pre-deploy cost estimate and user approval.

---

## 2. Execution Roadmap & Quality Gates (11 Phases)

| Phase | Scope | Quality Gate | Required Evidence |
| :--- | :--- | :--- | :--- |
| **Phase 1 — Research & Architecture** | Host/tool/MCP audit, `ENVIRONMENT_REPORT.md`, `ARCHITECTURE.md`, ADRs, `PROJECT_ROADMAP.md`, `PROJECT_STATUS.md` | **Gate 1** | All planning/architecture docs reviewed; missing free tools identified |
| **Phase 2 — Foundation** | Monorepo init, FastAPI MLOps service (`app/`), PostgreSQL/Redis local stack, Docker image, `pytest` unit tests | **Gate 2** | `pytest -v` passes (`4/4`+), non-root Docker build & `/health`/`/predict`/`/metrics` pass |
| **Phase 3 — Local Kubernetes** | Kind cluster (`atlasidp-local`), K8s deployment, Helm chart (`helm lint`), probes, scaling & ingress check | **Gate 3** | Pods `1/1 Running`, `helm lint` 0 failures, live endpoint checks via `port-forward` |
| **Phase 4 — Terraform** | Reusable Terraform modules, remote state bootstrap, dev/staging/prod/mumbai/sydney stacks, Checkov config | **Gate 4** | `terraform fmt -check`, `terraform validate` across all 14 stacks, Checkov scan passes |
| **Phase 5 — Backstage** | Local Backstage (`docker-compose`), `app-config.yaml`, 10-team catalog, `create-mlops-service` skeleton & validation | **Gate 5** | Backstage UI reachable (verified via Playwright), template renders & generates valid repo |
| **Phase 6 — CI/CD & GitOps** | GitHub Actions (OIDC, tests, Trivy, Checkov), Argo CD & Argo Rollouts canary (`20% -> 50% -> 100%`) + rollback test | **Gate 6** | Workflows validated; Argo Rollouts canary promotion & metric-triggered rollback tested on Kind |
| **Phase 7 — Security** | Kyverno policies on Kind, `SECURITY.md`, `THREAT_MODEL.md`, `STRIDE_ANALYSIS.md`, `COMPLIANCE_REPORT.md`, Trivy/Checkov | **Gate 7** | Kyverno rejects `non-compliant-test-pod.yaml` and accepts `compliant-test-pod.yaml` on Kind |
| **Phase 8 — Observability** | Local Prometheus, Grafana, OpenTelemetry Collector, SLO dashboards, multi-window burn-rate alerts | **Gate 8** | Simulated 5xx/latency spike triggers error-budget burn on Grafana and fires Prometheus alert |
| **Phase 9 — Multi-Region AWS (Approval Gated)** | Pre-deploy cost estimate + user approval, 6-account Organizations/SCPs, Mumbai (`ap-south-1`) & Sydney (`ap-southeast-2`) infra, S3/ECR CRR, Aurora Global DB | **Gate 9 (Part A)** | Live AWS validation + S3/ECR CRR verified (with immediate teardown option) |
| **Phase 10 — DR & FinOps** | 5 DR drills (`dr-failover.sh` + approved FIS in non-prod), `DR_TEST_REPORT.md` with measured RTO/RPO, FinOps dashboard | **Gate 9 (Part B)** | Measured RTO/RPO recorded vs `< 30m` / `< 5m` targets; FinOps cost breakdown published |
| **Phase 11 — Final QA & Release** | Full regression (`pytest`, Playwright, `terraform validate`, `helm lint`, Kustomize), security audit, 5-min demo script, release report | **Gate 10** | All 20 final deliverables verified, `PROJECT_STATUS.md` at 100% |
