# AtlasIDP — Multi-Region Self-Service Internal Developer Platform on AWS

> **Build once. Deploy anywhere. Recover automatically.**

[![MLOps Service CI/CD](https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform/actions/workflows/mlops-ci.yml/badge.svg)](https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform/actions/workflows/mlops-ci.yml)
[![Terraform PR Validation](https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform/actions/workflows/terraform-pr.yml/badge.svg)](https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform/actions/workflows/terraform-pr.yml)
[![Deploy AtlasIDP Portfolio to GitHub Pages](https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform/actions/workflows/pages.yml/badge.svg)](https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform/actions/workflows/pages.yml)

**Live AWS Public Endpoint (Sydney `ap-southeast-2`, Always Free Lambda)**: https://wquifgncqob3xodilpqtctenve0jqvkf.lambda-url.ap-southeast-2.on.aws/  
**Live Self-Service Portal & MLOps API (Vercel Hobby)**: https://atlasidp-dhinak0210-pixels-projects.vercel.app  
**Live Architecture & Portfolio Site (GitHub Pages)**: https://dhinak0210-pixel.github.io/multi-region-internal-developer-platform/  
**Public Repository**: https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform  
**Project Status**: 100% of Zero-Cost Local, Live Public Web Apps (`$0.00`), CI/CD, GitHub Security Governance & AWS Always-Free Lambda Portal Complete (AWS Scope A Backend verified; Paid Multi-Region EKS/Aurora Phase 9 gated on explicit Scope B/C cost approval — see [PROJECT_STATUS.md](PROJECT_STATUS.md)).

AtlasIDP is an enterprise-grade Internal Developer Platform (IDP) that enables engineering teams to self-service, deploy, observe, and recover MLOps services across multiple AWS regions (`ap-south-1` Mumbai active primary, `ap-southeast-2` Sydney warm standby) with automated security guardrails, GitOps progressive delivery, and FinOps cost governance.

---

## Core Capabilities

- **Multi-Account AWS Landing Zone**: 6-account / 3-OU AWS Organizations hierarchy (`Management`, `Security`, `Shared Services`, `Development`, `Staging`, `Production`) protected by SCPs.
- **Self-Service Developer Portal**: Backstage software template (`create-mlops-service`) scaffolding FastAPI microservices, Helm/K8s manifests, CI/CD, and Grafana dashboards.
- **Active-Passive Multi-Region Infrastructure**: Modular Terraform across `ap-south-1` (Mumbai Active) and `ap-southeast-2` (Sydney Standby) with Amazon EKS, Aurora PostgreSQL Global DB, DynamoDB Global Tables, S3 CRR, and ECR CRR.
- **Zero-Secret CI/CD & GitOps Progressive Delivery**: GitHub Actions OIDC (`id-token: write`), Trivy + Checkov gates, Argo CD `ApplicationSet`, and Argo Rollouts canary automation (`20% -> 50% -> 100%`) gated by Prometheus SLIs.
- **Defense-in-Depth Security**: AWS Organizations SCPs, Checkov IaC gates, Kyverno admission policies, IRSA, KMS encryption, and STRIDE threat model.
- **SLO Observability & Tested DR**: Multi-window burn-rate alerts (`99.9%` availability), AWS FIS chaos drills, and automated failover (`dr-failover.sh`) targeting `< 30 min` RTO and `< 5 min` RPO.
- **FinOps Governance**: Mandatory allocation tags, EC2 Spot + Graviton compute, VPC Endpoints, warm-standby DR sizing (~`$2,206/mo`), and AWS Budgets.

---

## Repository Map

```text
.
├── .github/
│   └── workflows/
│       └── mlops-ci.yml                          # GitHub Actions CI: pytest, Docker build, Trivy scan, OIDC permissions
├── applications/
│   └── mlops-service/                            # Reference FastAPI MLOps vertical slice
│       ├── app/                                  # main.py (/predict, /metrics), health.py (/health, /ready), model.py
│       ├── helm/mlops/                           # Chart.yaml & values.yaml metadata
│       ├── k8s/                                  # deployment.yaml & service.yaml (non-root, probes, limits)
│       ├── tests/test_app.py                     # Pytest API & Prometheus metrics test suite
│       ├── Dockerfile                            # Non-root python:3.12-slim container image
│       ├── requirements.txt                      # Python runtime & test dependencies
│       └── catalog-info.yaml                     # Backstage software catalog registration
├── docs/
│   ├── adr/                                      # Architecture Decision Records (001 Terraform, 002 Active-Passive)
│   ├── architecture/
│   │   └── architecture.md                       # Landing zone, multi-region, GitOps Mermaid diagrams & SLO table
│   ├── dr-reports/
│   │   ├── dr-drill-report.md                    # DR drill template, RTO/RPO formulas, FIS checklist
│   │   ├── dr-failover.sh                        # Executable multi-region DR failover automation (--dry-run supported)
│   │   └── fis-experiments.json                  # AWS FIS experiment template (EKS pod delete & 50% node termination)
│   ├── runbooks/                                 # Incident runbooks (region, database, eks, application, security)
│   ├── threat-model/stride.md                    # STRIDE threat matrix, mitigations, and verification checks
│   ├── demo-script.md                            # 5-minute live demo + 8 MNC interview Q&A walkthrough
│   └── finops-report.md                          # Monthly cost estimate, mandatory tagging schema, budget controls
├── gitops/
│   ├── argocd/mlops-application.yaml             # Multi-region Argo CD ApplicationSet (mumbai-prod & sydney-prod)
│   ├── clusters/{mumbai,sydney}/                 # Cluster-specific overlay directories
│   └── rollouts/
│       ├── mlops-rollout.yaml                    # Argo Rollouts canary spec (20% -> 50% -> 100% via ALB)
│       └── analysis-template.yaml                # Prometheus AnalysisTemplate (success >= 99.5%, p95 <= 350ms)
├── infrastructure/
│   ├── environments/
│   │   ├── mumbai/{main.tf,backend.tf}           # ap-south-1 active VPC, EKS, ECR CRR, S3 CRR, DynamoDB replica
│   │   ├── sydney/{main.tf,backend.tf}           # ap-southeast-2 standby VPC, EKS, ECR, S3 replica
│   │   └── {dev,staging,production}/             # Environment promotion directories
│   └── modules/                                  # Reusable TF modules: vpc, eks, database, ecr, s3-replication, iam, monitoring
├── observability/
│   ├── alerts/slo-alerts.yaml                    # PrometheusRule multi-window burn-rate alerts (14.4x, 6x, budget <10%)
│   ├── grafana/mlops-slo-dashboard.json          # Grafana Golden Signals & SLO dashboard
│   └── prometheus/                               # Prometheus configuration directory
├── platform/
│   ├── templates/mlops-service/                  # Backstage Scaffolder template.yaml & service skeleton/
│   └── {backstage,policies,terraform}/           # Platform control-plane configuration directories
└── security/
    ├── checkov/.checkov.yaml                     # Terraform IaC hard-fail security policy rules
    ├── kyverno/                                  # ClusterPolicies: non-root, resource limits, ECR registry & no :latest
    └── scp/                                      # AWS Organizations SCPs: region lockdown & S3 encryption/public block
```

---

## Quick Start (Local Vertical Slice + Kind)

### 1. Run & Test the MLOps FastAPI Service Locally

```bash
cd applications/mlops-service
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 -m pytest -v
uvicorn app.main:app --reload --port 8000
```

Verify endpoints in another terminal:

```bash
curl -s http://localhost:8000/health
curl -s http://localhost:8000/ready
curl -s -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"features": [0.8, 0.5, 0.2]}'
curl -s http://localhost:8000/metrics | grep http_requests_total
```

### 2. Build & Verify Container Image with Docker

```bash
docker build -t mlops-service:0.1.0 applications/mlops-service
docker run -d --name mlops-local -p 8000:8000 mlops-service:0.1.0
curl -fsS http://localhost:8000/health
docker rm -f mlops-local
```

### 3. Deploy & Verify on Local Kubernetes (Kind)

```bash
# Run the repeatable zero-cost Kind cluster suite (Kyverno, Argo Rollouts, Argo CD, Prometheus & live /api/catalog)
./scripts/kind-up.sh
./scripts/kind-deploy-test.sh
./scripts/kind-down.sh
```

### 4. Simulate Multi-Region DR Failover (`--dry-run`)

```bash
chmod +x docs/dr-reports/dr-failover.sh
./docs/dr-reports/dr-failover.sh --dry-run
```

---

## 10-Phase Build Roadmap (Verification & Teardown)

| Phase | Scope & Artifacts | Verification Commands | Teardown Commands |
| :--- | :--- | :--- | :--- |
| **1. Landing Zone & SCPs** | 6-account / 3-OU AWS Organizations hierarchy + `security/scp/*.json` | `aws organizations list-accounts && aws organizations list-policies --filter SERVICE_CONTROL_POLICY` | `aws organizations detach-policy --policy-id <POLICY_ID> --target-id <OU_ID> && aws organizations delete-policy --policy-id <POLICY_ID>` |
| **2. Remote State & IaC Gate** | S3 state (`atlasidp-terraform-state-ap-south-1`), DynamoDB lock (`atlasidp-terraform-locks`), Checkov (`security/checkov/.checkov.yaml`) | `checkov --config-file security/checkov/.checkov.yaml -d infrastructure/` | `aws s3 rb s3://atlasidp-terraform-state-ap-south-1 --force && aws dynamodb delete-table --table-name atlasidp-terraform-locks --region ap-south-1` |
| **3. Multi-Region Infra** | Apply `infrastructure/environments/mumbai` (`ap-south-1`) & `sydney` (`ap-southeast-2`), plus Aurora Global DB | `terraform -chdir=infrastructure/environments/mumbai validate && aws eks update-kubeconfig --region ap-south-1 --name atlasidp-mumbai-eks && kubectl get nodes` | `terraform -chdir=infrastructure/environments/sydney destroy -auto-approve && terraform -chdir=infrastructure/environments/mumbai destroy -auto-approve` |
| **4. Cluster Security** | Install Kyverno + apply `security/kyverno/*.yaml` (`ValidatingPolicy`: non-root, limits, ECR-only & no `:latest`) | `kubectl get validatingpolicy && kubectl apply -n kyverno-test -f security/kyverno/examples/non-compliant-test-pod.yaml` | `kubectl delete -f security/kyverno/ && helm uninstall kyverno -n kyverno` |
| **5. GitOps & Rollouts** | Install Argo CD & Argo Rollouts; apply `gitops/argocd/mlops-application.yaml` & `gitops/rollouts/*.yaml` | `kubectl get applicationset -n argocd && kubectl get rollout -n mlops-production` | `kubectl delete -f gitops/argocd/mlops-application.yaml && kubectl delete -f gitops/rollouts/` |
| **6. Zero-Secret CI/CD** | Configure GitHub OIDC IAM role (`sts:AssumeRoleWithWebIdentity`) & `.github/workflows/mlops-ci.yml` | `aws ecr describe-images --repository-name atlasidp/platform --region ap-south-1 && aws ecr describe-images --repository-name atlasidp/platform --region ap-southeast-2` | `aws ecr batch-delete-image --repository-name atlasidp/platform --region ap-south-1 --image-ids imageTag=<TAG>` |
| **7. Backstage Portal** | Register `platform/templates/mlops-service/template.yaml` & `applications/mlops-service/catalog-info.yaml` | `curl -fsS http://<BACKSTAGE_HOST>/api/catalog/entities?filter=metadata.name=mlops-service` | Unregister `catalog-info.yaml` in Backstage Catalog and archive scaffolded test repo |
| **8. SLO Observability** | Deploy Prometheus/Grafana; apply `observability/alerts/slo-alerts.yaml` & `mlops-slo-dashboard.json` | `kubectl get prometheusrule -n monitoring atlasidp-mlops-slo-rules` | `kubectl delete -f observability/alerts/slo-alerts.yaml` |
| **9. Chaos & DR Drills** | Register `docs/dr-reports/fis-experiments.json` & execute `docs/dr-reports/dr-failover.sh` | `./docs/dr-reports/dr-failover.sh --dry-run && aws fis list-experiment-templates --region ap-south-1` | `aws fis delete-experiment-template --id <TEMPLATE_ID> --region ap-south-1` |
| **10. FinOps & Budgets** | Enforce mandatory tags (`Project`, `Environment`, `Owner`, `CostCenter`, `ManagedBy`) & AWS Budgets (80%/100%) | `aws budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)"` | `aws budgets delete-budget --account-id "$(aws sts get-caller-identity --query Account --output text)" --budget-name atlasidp-monthly-budget` |

---

## Key Documentation

| Document | Purpose |
| :--- | :--- |
| [System Architecture](docs/architecture/architecture.md) | 6-account/3-OU landing zone, Mumbai/Sydney DR diagrams, Backstage-to-Rollouts flow, complete SLO table |
| [OIDC & RBAC Setup Guide](docs/security/oidc-setup.md) | Keycloak OIDC client setup, PKCE flow, fail-closed production guards, and RBAC role matrix |
| [Live Developer Catalog Architecture](docs/platform/live-catalog.md) | Live Argo CD, Kubernetes, Argo Rollouts, and Prometheus integration design and `LIVE`/`STALE`/`UNAVAILABLE`/`STATIC` states |
| [Local Kind Kubernetes Testing](docs/testing/local-kubernetes.md) | Repeatable Kind provisioning, Kyverno enforcement, Argo CD sync, canary rollback, and cleanup guide |
| [Production Readiness Reports](reports/production-readiness/FINAL_STATUS.md) | Consolidated zero-cost readiness acceptance checklist, test evidence (`TEST_REPORT.md`), and security posture (`SECURITY_REPORT.md`) |
| [ADR-001: Terraform over Crossplane](docs/adr/001-terraform-over-crossplane.md) | Rationale for separating Terraform (AWS primitives) and Argo CD (K8s workloads) |
| [ADR-002: Active-Passive Multi-Region](docs/adr/002-active-passive-multi-region.md) | Trade-off analysis for Warm Standby multi-region DR |
| [STRIDE Threat Model](docs/threat-model/stride.md) | Threat matrix, IAM/OIDC, Kyverno, SCP, KMS, and IMDSv2 mitigations |
| [FinOps & Cost-Control Report](docs/finops-report.md) | Estimated `$2,206/mo` cost breakdown, tagging schema, Spot/Graviton/VPC Endpoint savings |
| [5-Min Demo & Interview Script](docs/demo-script.md) | Live demo runbook and detailed walkthrough answers to 8 key MNC interview questions |
| [DR Drill Report](docs/dr-reports/dr-drill-report.md) | RTO/RPO formulas, failover execution checklist, and FIS drill matrix |
| [DR Failover Automation](docs/dr-reports/dr-failover.sh) | Automated Route 53 + Aurora + EKS failover script (`--dry-run` ready) |
| [FIS Chaos Experiment Template](docs/dr-reports/fis-experiments.json) | AWS FIS template for EKS pod deletion and 50% node group disruption |
| [Runbook: Region Failure](docs/runbooks/region-failure.md) | SEV-1 regional failover procedure |
| [Runbook: Database Failure](docs/runbooks/database-failure.md) | Aurora Global DB failover, replication lag, and connection saturation recovery |
| [Runbook: EKS Failure](docs/runbooks/eks-failure.md) | EKS control plane, node group, VPC CNI, and CoreDNS troubleshooting |
| [Runbook: Application Failure](docs/runbooks/application-failure.md) | Argo CD rollback, `CrashLoopBackOff`, `OOMKilled`, and `ImagePullBackOff` recovery |
| [Runbook: Security Incident](docs/runbooks/security-incident.md) | Compromised IAM containment, pod isolation, and secret rotation |
