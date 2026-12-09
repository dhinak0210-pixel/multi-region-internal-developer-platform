# AtlasIDP System Architecture

**AtlasIDP** is a multi-region, self-service Internal Developer Platform (IDP) on AWS designed to let MLOps and application teams scaffold, build, deploy, observe, and recover production services with built-in security, compliance, and FinOps guardrails.

This document details the AWS Organizations landing zone, the active-passive multi-region architecture across `ap-south-1` (Mumbai Primary) and `ap-southeast-2` (Sydney DR Standby), the Backstage-to-Argo Rollouts GitOps delivery pipeline, and platform Service Level Objectives (SLOs).

---

## 1. AWS Organizations Multi-Account Landing Zone (6 Accounts / 3 OUs)

AtlasIDP isolates governance, security telemetry, shared platform tooling, and workload environments into a **6-account, 3-Organizational Unit (OU)** AWS Organizations hierarchy protected by Service Control Policies (SCPs):

- **Management Account**: Root payer, AWS Organizations governance, Control Tower baselines, consolidated billing, and SCP attachment. No application workloads run here.
- **Security OU (`Security` Account)**: Delegated administrator for AWS GuardDuty, Security Hub, AWS Config aggregator, and centralized immutable Organization CloudTrail / VPC Flow Logs.
- **Shared Services OU (`Shared Services` Account)**: Hosts Backstage IDP control plane, primary Amazon ECR registry (`atlasidp/platform`), GitHub Actions OIDC federation roles, hub Argo CD controller, Amazon Managed Service for Prometheus (AMP), Amazon Managed Grafana (AMG), and Transit Gateway networking hub.
- **Workloads OU (`Development`, `Staging`, `Production` Accounts)**: Isolated runtime accounts hosting regional VPCs, Amazon EKS clusters, Aurora PostgreSQL Global Database, DynamoDB Global Tables, and KMS-encrypted S3 artifact buckets.

```mermaid
flowchart TD
    Root["AWS Organizations Root"]
    Mgmt["Management Account\n(Organizations, Control Tower, Billing, SCP Governance)"]

    SecOU["Security OU"]
    SharedOU["Shared Services OU"]
    WorkOU["Workloads OU"]

    SecAcct["Security Account\n(GuardDuty, Security Hub, Config, Org CloudTrail)"]
    SharedAcct["Shared Services Account\n(Backstage IDP, ECR Hub, GitHub OIDC Roles, Argo CD, AMP/AMG)"]

    DevAcct["Development Account\n(Sandbox EKS, Rapid Iteration)"]
    StgAcct["Staging Account\n(Pre-Prod Canary & FIS Chaos Validation)"]
    ProdAcct["Production Account\n(ap-south-1 Active & ap-southeast-2 Standby)"]

    SCP1["SCP: deny-unauthorized-regions.json\n(Allow ap-south-1, ap-southeast-2, us-east-1)"]
    SCP2["SCP: deny-public-s3-and-unencrypted.json\n(Block Public S3, Enforce TLS & KMS/AES256)"]

    Root --> Mgmt
    Root --> SecOU
    Root --> SharedOU
    Root --> WorkOU

    SecOU --> SecAcct
    SharedOU --> SharedAcct
    WorkOU --> DevAcct
    WorkOU --> StgAcct
    WorkOU --> ProdAcct

    SCP1 -.->|"Attached"| SharedOU
    SCP1 -.->|"Attached"| WorkOU
    SCP2 -.->|"Attached"| SecOU
    SCP2 -.->|"Attached"| SharedOU
    SCP2 -.->|"Attached"| WorkOU
```

### Guardrails Applied Across OUs

| Control | Policy Artifact | Scope | Purpose |
| :--- | :--- | :--- | :--- |
| Region Lockdown | [deny-unauthorized-regions.json](../../security/scp/deny-unauthorized-regions.json) | Shared Services & Workloads OUs | Blocks resource creation outside `ap-south-1`, `ap-southeast-2`, and global control-plane `us-east-1` (exempting break-glass admin). |
| S3 Public & Encryption Lock | [deny-public-s3-and-unencrypted.json](../../security/scp/deny-public-s3-and-unencrypted.json) | Security, Shared Services & Workloads OUs | Denies disabling S3 Public Access Block, public ACLs, non-TLS transport, and unencrypted `PutObject` calls. |
| IaC Pre-Merge Scan | [.checkov.yaml](../../security/checkov/.checkov.yaml) | Terraform PRs | Hard-fails CI on public S3, unencrypted EKS secrets (`CKV_AWS_38`), missing KMS rotation (`CKV_AWS_7`), or disabled EKS logging (`CKV_AWS_58`). |

---

## 2. Multi-Region Active-Passive Architecture (`ap-south-1` & `ap-southeast-2`)

AtlasIDP implements an **Active-Passive (Warm Standby)** multi-region topology (see [ADR-002](../adr/002-active-passive-multi-region.md)):

- **Primary Active Region (`ap-south-1`, Mumbai)**: Serves 100% of production traffic via Route 53 failover DNS (`PRIMARY`), Application Load Balancer, and EKS cluster `atlasidp-mumbai-eks` (`10.10.0.0/16` across 2 AZs).
- **Standby DR Region (`ap-southeast-2`, Sydney)**: Maintains a warm-standby EKS cluster `atlasidp-sydney-eks` (`10.20.0.0/16` across 2 AZs) running minimal node capacity (`min_size = 1`, `desired_size = 2`) with pre-replicated container images, model artifacts, and database state ready to scale upon failover.

```mermaid
flowchart TB
    Clients["External Clients & MLOps Consumers"]
    R53["Amazon Route 53\n(Failover Routing + ALB Health Checks 30s x 3)"]

    subgraph Mumbai["Primary Region: ap-south-1 (Mumbai Active - VPC 10.10.0.0/16)"]
        M_ALB["Application Load Balancer\n(Primary Endpoint)"]
        M_EKS["Amazon EKS: atlasidp-mumbai-eks\n(Private Subnets, IRSA, Kyverno, Argo Rollouts)"]
        M_App["mlops-inference-api Pods\n(Non-Root, Resource Limits, Prometheus /metrics)"]
        M_Aurora["Aurora PostgreSQL Global DB\n(Primary Writer + Reader)"]
        M_DDB["DynamoDB Table\n(atlasidp-metadata)"]
        M_S3["S3 Bucket + KMS\n(atlasidp-model-artifacts-mumbai)"]
        M_ECR["ECR Primary + KMS\n(atlasidp/platform)"]
    end

    subgraph Sydney["Standby DR Region: ap-southeast-2 (Sydney Warm Standby - VPC 10.20.0.0/16)"]
        S_ALB["Application Load Balancer\n(Failover Endpoint)"]
        S_EKS["Amazon EKS: atlasidp-sydney-eks\n(Warm Standby Nodes, Scale-On-Failover)"]
        S_App["mlops-inference-api Pods\n(Argo CD Synced, Warm Replicas)"]
        S_Aurora["Aurora PostgreSQL Global DB\n(Read-Only Secondary, Promoted on DR)"]
        S_DDB["DynamoDB Global Replica\n(atlasidp-metadata)"]
        S_S3["S3 Replica Bucket + KMS\n(atlasidp-model-artifacts-sydney)"]
        S_ECR["ECR Replica + KMS\n(atlasidp/platform)"]
    end

    subgraph Ops["DR Automation, Chaos & Observability"]
        DR["dr-failover.sh\n(Route 53 + Aurora Failover + EKS Verify + RTO Calc)"]
        FIS["AWS FIS Chaos Drills\n(Pod Delete + 50% Nodegroup Termination)"]
        Obs["Observability Stack\n(Prometheus, AMP, AMG, CloudWatch Alarms)"]
    end

    Clients --> R53
    R53 -->|"PRIMARY (Healthy)"| M_ALB
    R53 -.->|"SECONDARY (Failover on 3x30s Failure)"| S_ALB

    M_ALB --> M_EKS --> M_App
    S_ALB --> S_EKS --> S_App

    M_App --> M_Aurora
    M_App --> M_DDB
    M_App --> M_S3
    M_EKS --> M_ECR

    S_App --> S_Aurora
    S_App --> S_DDB
    S_App --> S_S3
    S_EKS --> S_ECR

    M_Aurora -->|"Storage-Level Async Replication (< 1s typical lag)"| S_Aurora
    M_DDB <-->|"DynamoDB Global Tables Replication"| S_DDB
    M_S3 -->|"S3 CRR (KMS Encrypted)"| S_S3
    M_ECR -->|"ECR Cross-Region Replication"| S_ECR

    DR -.->|"Health Check, Promote DB, Validate DNS & EKS"| Sydney
    FIS -.->|"Controlled Fault Injection"| M_EKS
    M_App --> Obs
    S_App --> Obs
```

### Regional Infrastructure & Replication Matrix

| Layer | `ap-south-1` (Mumbai Active) | `ap-southeast-2` (Sydney Standby) | Replication / Failover Mechanism |
| :--- | :--- | :--- | :--- |
| **DNS & Traffic** | Route 53 Primary Record (`PRIMARY`) | Route 53 Secondary Record (`SECONDARY`) | Route 53 health checks (`3 x 30s` intervals) trigger automatic DNS failover (~90s detection + TTL). |
| **Network (VPC)** | `10.10.0.0/16` (2 public, 2 private AZ subnets, NAT GW, Flow Logs) | `10.20.0.0/16` (2 public, 2 private AZ subnets, NAT GW, Flow Logs) | Isolated regional VPCs provisioned via `infrastructure/modules/vpc` (no single-region blast radius). |
| **Compute (EKS)** | `atlasidp-mumbai-eks` (v1.31, IRSA OIDC, KMS secrets, workload NG) | `atlasidp-sydney-eks` (v1.31, warm standby, scales on failover) | Managed via Terraform (`infrastructure/modules/eks`) + Argo CD `ApplicationSet`. |
| **Relational DB** | Aurora PostgreSQL Global DB (`atlasidp-global-db` Writer) | Aurora Secondary Cluster (Read-Only) | Storage-level async replication (`< 1s` typical lag); promoted via `aws rds failover-global-cluster`. |
| **Metadata Store** | DynamoDB `atlasidp-metadata` (`PAY_PER_REQUEST`, PITR, SSE) | DynamoDB Global Replica (`ap-southeast-2`) | Active-active multi-region DynamoDB replication via `infrastructure/modules/database`. |
| **Model Artifacts** | S3 `atlasidp-model-artifacts-mumbai-<acct>` (KMS CMK + versioning) | S3 `atlasidp-model-artifacts-sydney-<acct>` (KMS CMK + versioning) | S3 Cross-Region Replication (`infrastructure/modules/s3-replication`) for SSE-KMS encrypted objects. |
| **Container Images** | ECR `atlasidp/platform` (`scan_on_push`, KMS encrypted) | ECR `atlasidp/platform` replica (`ap-southeast-2`) | ECR Cross-Region Replication configured in `infrastructure/modules/ecr`. |

---

## 3. Self-Service GitOps & Progressive Delivery Flow

Developers provision and ship services without touching AWS consoles or static credentials:

1. **Self-Service Scaffolding (Backstage)**: An engineer fills in the `create-mlops-service` template (`platform/templates/mlops-service/template.yaml`) specifying service name, team, environment, primary AWS region, and deployment strategy (`canary` or `rolling`). Backstage Scaffolder renders the FastAPI + Helm + K8s skeleton, publishes the GitHub repository, and registers `catalog-info.yaml`.
2. **Zero-Secret CI & Security Gates (GitHub Actions OIDC)**: Code pushes trigger `.github/workflows/mlops-ci.yml`: unit tests (`pytest`), IaC security checks (`Checkov`), Docker image build (non-root `appuser`), and CVE scanning (`Trivy`). GitHub Actions exchanges an OIDC JWT (`id-token: write`) for short-lived AWS IAM credentials via `sts:AssumeRoleWithWebIdentity` and pushes an immutable SHA-tagged image to `ap-south-1` ECR.
3. **Cross-Region Artifact Sync (ECR CRR)**: ECR automatically replicates the signed, immutable image to `ap-southeast-2`.
4. **Multi-Cluster GitOps Sync (Argo CD `ApplicationSet`)**: CI updates the image tag in GitOps (`gitops/rollouts/mlops-rollout.yaml`). Argo CD `ApplicationSet` (`atlasidp-mlops-serving`) detects the commit and reconciles both `mumbai-prod` and `sydney-prod` with `selfHeal: true` and `prune: true`.
5. **Admission & Progressive Canary (Kyverno + Argo Rollouts)**: Kyverno enforces non-root execution, CPU/memory requests & limits, and approved ECR image tags. Argo Rollouts shifts ALB traffic (`20%` -> `5m` -> `50%` -> `10m` -> `100%`) while `AnalysisTemplate` (`mlops-canary-slo-check`) continuously queries Prometheus (`success-rate >= 0.995` and `p95-latency <= 0.35s`), triggering automatic rollback on SLO regression.

```mermaid
flowchart LR
    Dev["Developer"] -->|"1. Select create-mlops-service"| BS["Backstage IDP\n(Scaffolder & Catalog)"]
    BS -->|"2. Render Skeleton & Publish"| GH["GitHub Repo\n(App, Helm, catalog-info.yaml)"]
    GH -->|"3. PR / Push to main"| GHA["GitHub Actions CI\n(pytest, Checkov, Docker, Trivy)"]
    GHA -->|"4. AssumeRoleWithWebIdentity\n(Short-Lived OIDC Token)"| OIDC["AWS IAM OIDC Provider\n(No Static Keys)"]
    OIDC -->|"5. Push Immutable SHA Image"| ECR_M["ECR Primary\n(ap-south-1)"]
    ECR_M -->|"6. Automated CRR"| ECR_S["ECR Standby\n(ap-southeast-2)"]
    GHA -->|"7. Commit Image Tag"| GitOps["GitOps Repo\n(gitops/rollouts/mlops-rollout.yaml)"]
    GitOps -->|"8. Reconcile ApplicationSet"| ArgoCD["Argo CD\n(mumbai-prod & sydney-prod)"]
    ArgoCD -->|"9. Enforce Pod Policies"| Kyv["Kyverno Admission Control\n(Non-Root, Limits, ECR-Only)"]
    Kyv -->|"10. Deploy Canary Steps\n(20% -> 50% -> 100%)"| Rollout["Argo Rollouts + ALB"]
    Prom["Prometheus & SLO Rules\n(success >= 99.5%, p95 <= 350ms)"] -->|"11. Continuous Metric Gate"| Rollout
    Rollout -->|"12a. Breach -> Auto Rollback"| GitOps
    Rollout -->|"12b. Pass -> Promote 100%"| Graf["Grafana Golden Signals\n& Burn-Rate Alerts"]
```

---

## 4. Platform Service Level Objectives (SLOs)

All production MLOps inference services deployed through AtlasIDP are governed by the following SLOs, enforced via Prometheus recording/alerting rules ([slo-alerts.yaml](../../observability/alerts/slo-alerts.yaml)), Argo Rollouts `AnalysisTemplate` ([analysis-template.yaml](../../gitops/rollouts/analysis-template.yaml)), and quarterly DR drills.

| Category | SLI / Metric | Platform SLO Target | Error Budget / Guardrail | Measurement & Alerting Source |
| :--- | :--- | :--- | :--- | :--- |
| **Availability** | Successful HTTP requests (`non-5xx / total`) over rolling 30d window | **`99.9%`** | **`0.1%` error budget** (~43.2 min/month); Critical burn alert at `14.4x` (5m & 1h), Warning at `6x` (1h & 6h), Budget freeze `< 10%` remaining | `atlasidp:mlops_api:error_ratio:*` & `MLOpsAPISLOBurnRateCritical` in `observability/alerts/slo-alerts.yaml` |
| **Latency (p95)** | 95th-percentile HTTP request duration (`http_request_duration_seconds_bucket`) | **`< 500 ms`** (`0.5 s`) | Canary promotion gate enforces tighter **`<= 350 ms`** (`0.35 s`) over 5x1m intervals (`failureLimit: 2`) | Grafana `API p95 Latency` panel & `mlops-canary-slo-check` `AnalysisTemplate` |
| **Error Rate** | HTTP 5xx error ratio across `mlops-serving` namespace | **`< 1%`** | Canary promotion gate aborts rollout if error rate reaches **`>= 0.5%`** (`success-rate < 0.995`) | `http_requests_total{status=~"5.."}` in `mlops-slo-dashboard.json` |
| **Deploy Success** | Percentage of GitOps rollouts reaching `100%` without manual or automated abort | **`> 95%`** | Trivy CVE scan + Checkov IaC gate + canary `AnalysisTemplate` prevent bad builds from reaching `100%` | GitHub Actions workflow runs + Argo Rollouts revision history |
| **DR RTO** | `T_service_restored (ap-southeast-2) - T_failure_detected (ap-south-1)` | **`< 30 min`** | Internal DR drill stretch target **`< 15 min`** using automated `dr-failover.sh` | Measured and output by `docs/dr-reports/dr-failover.sh` & logged in `dr-drill-report.md` |
| **DR RPO** | `T_last_committed_tx (ap-south-1) - T_latest_replicated_tx (ap-southeast-2)` | **`< 5 min`** | Internal Aurora Global DB target **`< 1 min`** (typical storage replication lag `< 1 s`; DynamoDB/S3/ECR async CRR) | CloudWatch `AuroraGlobalDBReplicationLag` + S3/ECR replication metrics |

---

## 5. Related Documentation

- [ADR-001: Terraform over Crossplane](../adr/001-terraform-over-crossplane.md)
- [ADR-002: Active-Passive Multi-Region Architecture](../adr/002-active-passive-multi-region.md)
- [STRIDE Threat Model](../threat-model/stride.md)
- [FinOps & Cost-Control Report](../finops-report.md)
- [DR Drill Report](../dr-reports/dr-drill-report.md), [DR Failover Script](../dr-reports/dr-failover.sh), and [FIS Chaos Template](../dr-reports/fis-experiments.json)
- [Operational Runbooks](../runbooks/region-failure.md)
