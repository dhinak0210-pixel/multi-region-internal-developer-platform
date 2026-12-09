# ARCHITECTURE.md — AtlasIDP Architecture Overview

> **Canonical Reference**: Full multi-account, multi-region diagrams, replication matrix, and GitOps pipeline details live in [docs/architecture/architecture.md](docs/architecture/architecture.md). This top-level architecture specification adds the **Component Continuity Classification** and **Zero-Cost Local Development Topology**.

---

## 1. Multi-Account & Multi-Region AWS Target Architecture

- **Accounts (6 accounts across 3 OUs)**: `Management` (Root), `Security` (Security OU: CloudTrail, GuardDuty, Security Hub, Config), `Shared Services` (Infrastructure OU: Backstage, ECR hub, GitHub OIDC roles, Argo CD, AMP/AMG), `Development`, `Staging`, and `Production` (Workloads OU).
- **Regions**: Primary Active `ap-south-1` (Mumbai, `10.10.0.0/16`) and Secondary Warm Standby `ap-southeast-2` (Sydney, `10.20.0.0/16`).

### Component Availability & Recovery Classification

| Platform Component | Continuity Strategy | Rationale | Failover / Recovery Dependency |
| :--- | :--- | :--- | :--- |
| **Developer Portal (Backstage)** | **Active-Active (or Independent)** | Developers across all 10 teams must scaffold and inspect services even during a workload-region incident. | Stateless container backed by PostgreSQL; deployed in `Shared Services` (and runnable locally via Docker Compose). |
| **Amazon EKS & MLOps Workloads** | **Active-Passive (Warm Standby)** | Avoids active-active cross-region state synchronization complexity and halves baseline compute spend while keeping DR nodes ready. | Route 53 failover DNS (`3 x 30s` health checks) + Argo CD `ApplicationSet` + `dr-failover.sh` scaling & readiness verification. |
| **Aurora PostgreSQL Global DB** | **Active-Passive** | Prevents split-brain writes across regions; storage-level replication maintains low async lag (`< 1s` typical). | DNS failover alone does **not** promote the secondary cluster; `dr-failover.sh` explicitly checks replication lag and executes `aws rds failover-global-cluster`. |
| **S3 Model Artifacts** | **Cross-Region Replication (CRR)** | Ensures trained model artifacts encrypted with KMS CMK exist durably in `ap-southeast-2` prior to outage. | Automated S3 CRR (`infrastructure/modules/s3-replication`); validated by read check in `ap-southeast-2`. |
| **Amazon ECR Container Images** | **Cross-Region Replication (CRR)** | Ensures immutable SHA-tagged inference images are locally pullable by Sydney EKS without cross-region pull failure during a Mumbai outage. | Automated ECR CRR (`infrastructure/modules/ecr`). |
| **Prometheus & Grafana** | **Independent per Region** | Regional observability must survive an outage in the other region without cross-region scrape dependencies. | Independent `kube-prometheus-stack` + OpenTelemetry Collector in `ap-south-1` and `ap-southeast-2`. |
| **Route 53 DNS** | **Failover Routing** | Automated health-checked traffic steering from primary Mumbai ALB to Sydney DR ALB. | Paired with explicit DB promotion and EKS endpoint health validation before declaring recovery complete. |

---

## 2. Zero-Cost Local Development Topology (Current Active Mode)

Before provisioning any paid AWS infrastructure, AtlasIDP runs a complete local vertical slice on zero-cost open-source software:

```mermaid
flowchart LR
    Dev["Developer / Engineer"] -->|"UI & Templates"| BS["Backstage Portal\n(Local Docker / Node)"]
    BS -->|"PostgreSQL"| PG["PostgreSQL 16\n(Local Container)"]
    Dev -->|"kubectl / Helm"| Kind["Kind Cluster: atlasidp-local\n(Kubernetes v1.31.2)"]
    Kind -->|"MLOps Inference"| App["FastAPI mlops-service\n(/health, /ready, /predict, /metrics)"]
    Kind -->|"Admission Control"| Kyv["Kyverno Policies\n(Non-Root, Limits, ECR/Tag Rules)"]
    Kind -->|"GitOps & Canary"| Argo["Argo CD + Argo Rollouts"]
    Prom["Local Prometheus & OTel"] -->|"Scrape /metrics"| App
    Graf["Local Grafana"] -->|"Dashboards & Alerts"| Prom
```

---

## 3. Target SLOs (Proposed — Subject to Measured Verification)

| Metric | Target | Verification Gate |
| :--- | :--- | :--- |
| **Monthly Availability** | `99.9%` (`0.1%` error budget) | Gate 8 (simulated 5xx burn-rate test) |
| **API p95 Latency** | `< 300 ms` (local test workload) / `< 500 ms` (production SLO) | Gate 8 (load test + Grafana p95 panel) |
| **API 5xx Error Rate** | `< 1%` (canary abort `< 0.5%`) | Gate 6 & Gate 8 |
| **DR RTO** | `< 30 min` (target `< 60 min` max) | Gate 9 (`dr-failover.sh` measured timestamps) |
| **DR RPO** | `< 5 min` (target `< 15 min` max) | Gate 9 (`AuroraGlobalDBReplicationLag` / drill measurement) |

---

## 4. Architecture Decision Records

- [ADR-001: Terraform over Crossplane](docs/adr/001-terraform-over-crossplane.md)
- [ADR-002: Active-Passive Multi-Region Architecture](docs/adr/002-active-passive-multi-region.md)
