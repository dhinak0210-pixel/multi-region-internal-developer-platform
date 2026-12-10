# System Threat Model — AtlasIDP

> **Scope**: End-to-end architectural threat model for **AtlasIDP** covering the self-service developer portal (`platform/backstage/`), CI/CD supply chain (`.github/workflows/`), AWS Organizations multi-account landing zone (`security/scp/`), multi-region infrastructure (`infrastructure/`), GitOps delivery (`gitops/`), Kubernetes runtime (`security/kyverno/`), and regional data persistence (`Aurora PostgreSQL Global DB`, `Amazon S3`, `Amazon DynamoDB`, `AWS KMS`).

---

## 1. End-to-End Data Flows & Trust Boundaries

The primary delivery and runtime execution path flows across seven trust boundaries from developer self-service to persistent data storage:

`Developer -> Backstage -> GitHub Repository -> GitHub Actions (OIDC) -> Amazon ECR -> Argo CD -> Amazon EKS -> Aurora PostgreSQL / S3`

### Architecture & Trust Boundary Diagram

```mermaid
flowchart TB
    subgraph TB1["TB-1: External & Developer Edge"]
        Dev["Developer / Platform Engineer"]
        Client["External MLOps API Consumers"]
        R53["Route 53 Failover DNS + ALB"]
    end

    subgraph TB2["TB-2: Backstage Control Plane"]
        BS["Backstage Portal (Port 7007)"]
        BSPG["Backstage PostgreSQL 16"]
    end

    subgraph TB3["TB-3: GitHub & CI/CD OIDC Boundary"]
        GH["GitHub Repo & Protected main"]
        GHA["GitHub Actions Runner\n(pytest, Checkov, Trivy, OIDC JWT)"]
        OIDC["AWS IAM OIDC Provider\n(token.actions.githubusercontent.com)"]
        TFState["Terraform State S3 + DynamoDB Locks"]
    end

    subgraph TB4["TB-4: Registry & GitOps Supply Chain"]
        ECR_M["ECR Primary (ap-south-1, KMS, Immutable)"]
        ECR_S["ECR Replica (ap-southeast-2, CRR)"]
        Argo["Argo CD ApplicationSet (selfHeal, prune)"]
    end

    subgraph TB5["TB-5: EKS Control Plane & Node Runtime"]
        K8sAPI["EKS API Server (Private Endpoint)"]
        Kyv["Kyverno Admission + PSA Restricted"]
        Rollout["Argo Rollouts + MLOps Pods (UID 1000)"]
        Node["EC2 Worker Nodes (VPC Private Subnets)"]
    end

    subgraph TB6["TB-6: Regional Data & Replication"]
        IRSA["IRSA / EKS Pod Identity Role"]
        S3_M["S3 Model Artifacts (ap-south-1, KMS)"]
        S3_S["S3 Replica Bucket (ap-southeast-2, CRR)"]
        Aurora["Aurora PostgreSQL Global DB (TLS + KMS)"]
        DDB["DynamoDB Global Table (atlasidp-metadata)"]
        KMS["AWS KMS CMKs & Secrets Manager"]
    end

    subgraph TB7["TB-7: AWS Organizations & Security Perimeter"]
        SCP["Organizations SCPs (Region & S3 Locks)"]
        SecAcct["Security Account\n(CloudTrail, GuardDuty, Security Hub, Config)"]
        DR["DR Automation (dr-failover.sh & AWS FIS)"]
    end

    Dev -->|"DF-01: Scaffold Service"| BS
    BS -->|"DF-02: Catalog Persistence"| BSPG
    BS -->|"DF-03: Publish Repo + catalog-info.yaml"| GH
    Dev -->|"DF-04: PR / Merge to main"| GH
    GH -->|"DF-05: Trigger CI/CD"| GHA
    GHA -->|"DF-06: AssumeRoleWithWebIdentity"| OIDC
    OIDC -->|"DF-07: State Read/Write"| TFState
    GHA -->|"DF-08: Push Scanned SHA Image"| ECR_M
    ECR_M -->|"DF-09: ECR CRR"| ECR_S
    GHA -->|"DF-10: GitOps Tag Bump"| GH
    GH -->|"DF-11: GitOps Pull"| Argo
    Argo -->|"DF-12: Reconcile Rollout"| K8sAPI
    K8sAPI -->|"DF-13: Validate Manifests"| Kyv
    Kyv --> Rollout
    Rollout --> Node
    ECR_M -->|"DF-14: Image Pull"| Node
    Client -->|"DF-15: HTTPS /predict"| R53 --> Rollout
    Rollout -->|"DF-16: IRSA STS Exchange"| IRSA
    IRSA -->|"DF-17: S3 GetObject + KMS Decrypt"| S3_M
    Rollout -->|"DF-18: TLS SQL (rds.force_ssl=1)"| Aurora
    Rollout -->|"DF-19: Metadata Ops"| DDB
    S3_M -->|"DF-20: S3 CRR (KMS)"| S3_S
    KMS --- S3_M
    KMS --- Aurora
    SCP -.->|"Enforces Perimeter"| OIDC
    SCP -.->|"Enforces Perimeter"| S3_M
    SecAcct -.->|"Monitors & Audits"| K8sAPI
    DR -.->|"Failover & Chaos"| Aurora
```

### Numbered Data Flow Specification

| Flow ID | Source -> Destination | Protocol & Payload | Authentication & Authorization | Encryption & Guardrails | Crossed Boundary |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **DF-01** | Developer -> Backstage Portal (`platform/backstage/`) | HTTPS/HTTP (`:7007`), `create-mlops-service` parameters | Local dev: `guest` provider; Target prod: SSO/GitHub OIDC + catalog group ownership | Input regex (`^[a-z0-9-]+$`) and enum validation in `template.yaml` | **TB-1 -> TB-2** |
| **DF-02** | Backstage -> PostgreSQL 16 (`atlasidp-backstage-postgres`) | PostgreSQL TCP `5432`, catalog entities & scaffolder state | `POSTGRES_USER` / `POSTGRES_PASSWORD` injected via env vars | Isolated Docker bridge network (`atlasidp-portal`) / Aurora TLS in AWS | **TB-2 internal** |
| **DF-03** | Backstage Scaffolder -> GitHub (`publish:github`) | HTTPS REST API, rendered 16-file skeleton repository | `GITHUB_TOKEN` injected via env (`app-config.yaml`) | Scoped repo creation; `allowedHosts: ["github.com"]` | **TB-2 -> TB-3** |
| **DF-04** | Developer -> GitHub (`main` branch / PRs) | Git over HTTPS/SSH, application & Terraform code changes | GitHub SSO + MFA + branch protection + PR peer review | Checkov (`terraform-pr.yml`) & Trivy (`mlops-ci.yml`) mandatory checks | **TB-1 -> TB-3** |
| **DF-05 / DF-06** | GitHub Actions Runner -> AWS STS (`AssumeRoleWithWebIdentity`) | HTTPS TLS, signed GitHub OIDC JWT (`id-token: write`) | AWS IAM OIDC provider validates `aud=sts.amazonaws.com` & `sub` (`repo:<owner/repo>:<ref>`) | Zero static AWS keys; 1-hour session limit (`max_session_duration = 3600`) | **TB-3 -> TB-7** |
| **DF-07** | GitHub Actions / Terraform -> S3 State & DynamoDB Locks | HTTPS TLS, `.tfstate` JSON & `LockID` | IAM `github-cicd-role` scoped to `atlasidp-terraform-state-ap-south-1` & `atlasidp-terraform-locks` | S3 SSE-KMS (`aws_kms_key.state`), `aws:SecureTransport` enforced, DynamoDB KMS + PITR | **TB-3 -> TB-6** |
| **DF-08 / DF-09** | GitHub Actions -> ECR (`ap-south-1`) -> ECR Replica (`ap-southeast-2`) | Docker Registry v2 HTTPS, immutable SHA/SemVer OCI layers | OIDC short-lived STS token + ECR repository policy; only runs after Trivy `CRITICAL,HIGH` exit-code `1` gate | ECR `KMS` encryption (`aws_kms_key.ecr`), `IMMUTABLE` tags, `scan_on_push = true` | **TB-3 -> TB-4** |
| **DF-10 / DF-11** | CI (`gitops-tag-bump`) -> GitOps Repo -> Argo CD `ApplicationSet` | Git commit on `gitops/clusters/{mumbai,sydney}/kustomization.yaml` | GitHub `production` environment manual approval required before tag bump; Argo CD read-only Git pull | `selfHeal: true`, `prune: true`, `allowEmpty: false` (`mlops-application.yaml`) | **TB-3 -> TB-4** |
| **DF-12 / DF-13** | Argo CD -> EKS API Server -> Kyverno Webhook | Kubernetes API HTTPS (`6443`), `Rollout` / `Pod` manifests | Argo CD cluster credentials / IAM role; private EKS endpoint (`eks_endpoint_public_access = false`) | 5 Kyverno `ClusterPolicy` (`Enforce`) + Namespace PSA `restricted` + `ResourceQuota` | **TB-4 -> TB-5** |
| **DF-14** | EKS Worker Node (`kubelet`) -> Amazon ECR | HTTPS TLS, container image layer pull | EKS node IAM role (`AmazonEC2ContainerRegistryReadOnly`) + KMS decrypt | Regional ECR endpoint pulls only (`*.dkr.ecr.<region>.amazonaws.com`) | **TB-4 -> TB-5** |
| **DF-15** | External Client -> Route 53 -> ALB -> `mlops-inference-api` Pod | HTTPS/HTTP (`POST /predict`, `GET /health`, `GET /ready`, `GET /metrics`) | Public ingress / API consumers; Pydantic payload validation (`list[float]`, `min_length=1`) | ALB TLS termination, Route 53 `3x30s` health checks, Canary `AnalysisTemplate` SLO gate | **TB-1 -> TB-5** |
| **DF-16 / DF-17** | MLOps Pod -> AWS STS -> S3 Model Artifacts (`ap-south-1`) | HTTPS TLS, ServiceAccount projected JWT (IRSA) or Pod Identity agent | `mlops-service-role` scoped to `system:serviceaccount:mlops-serving:mlops-service` | Read-only S3 policy + KMS `Decrypt`; `automountServiceAccountToken: false` where unused | **TB-5 -> TB-6** |
| **DF-18 / DF-19** | Application Pod -> Aurora Global DB (`5432`) & DynamoDB (`443`) | PostgreSQL wire protocol / AWS DynamoDB HTTPS | IAM DB auth / Secrets Manager managed master password; VPC SG restricted to VPC CIDR | `rds.force_ssl = 1`, Aurora KMS CMK storage encryption, DynamoDB SSE + PITR | **TB-5 -> TB-6** |
| **DF-20** | Primary `ap-south-1` Data Stores -> DR `ap-southeast-2` | AWS internal backbone replication (Aurora storage, S3 CRR, DynamoDB Global Tables) | Dedicated S3 CRR IAM role (`${bucket}-crr-role`), AWS-managed Aurora/DDB replication | S3 CRR enforces SSE-KMS re-encryption with destination KMS CMK (`dr_s3_kms_key_arn`) | **TB-6 cross-region** |

---

## 2. Trust Boundaries

| Boundary ID | Name | Perimeter Definition | Why Crossing Requires Security Controls |
| :--- | :--- | :--- | :--- |
| **TB-1** | **External Internet & Developer Edge** | Untrusted external traffic and developer browsers crossing Route 53 / ALB ingress or local Backstage `:7007` / GitHub web UI. | Entry point for unauthenticated network attacks, DDoS, malformed `/predict` inference requests, and credential phishing. |
| **TB-2** | **Backstage Portal & Catalog Database** | Separation between Backstage UI/Scaffolder engine (`platform/backstage/`), local/RDS PostgreSQL database, and outbound GitHub API integration. | Holds `GITHUB_TOKEN` for repository publishing and renders templates into executable GitOps/CI pipelines. |
| **TB-3** | **GitHub Repository & Actions CI/CD to AWS IAM (OIDC)** | Separation between untrusted PR branches, protected `main` branch, ephemeral GitHub Actions runners, and AWS IAM / Terraform remote state. | Compromise of a workflow, PR context, or OIDC `sub` claim could grant unauthorized AWS ECR push or Terraform state manipulation. |
| **TB-4** | **Container Registry & GitOps Control Plane to EKS** | Separation between OCI artifact storage (ECR `ap-south-1` / `ap-southeast-2`), GitOps manifests (`gitops/`), and Argo CD reconciliation into EKS clusters. | Supply-chain boundary: tampered images or mutated GitOps manifests directly deploy code across production regions. |
| **TB-5** | **EKS Control Plane & Host Node to Pod Container Runtime** | Separation between Kubernetes API server, kubelet/EC2 worker nodes (VPC private subnets), and tenant `mlops-service` containers. | Prevents container breakout, root privilege escalation, IMDS credential theft, and noisy-neighbor denial of service. |
| **TB-6** | **EKS Workload Pod to Regional Data Services & CRR** | Separation between application compute pods and persistent AWS data services (S3, Aurora PostgreSQL, DynamoDB, KMS, Secrets Manager) plus cross-region replication. | Protects model IP, application state, encryption keys, and database credentials against exfiltration or cross-region corruption. |
| **TB-7** | **AWS Organizations Governance & Security Account Perimeter** | Account-level boundary between `Management`/`Security` accounts, member accounts (`Shared Services`, `Dev`, `Staging`, `Prod`), SCPs, and DR/FIS automation (`dr-failover.sh`). | Ensures member account admins or compromised roles cannot disable GuardDuty/CloudTrail/S3 Public Access Block or provision shadow infra in unapproved regions. |

---

## 3. Critical Assets & Security Classification

| Asset ID | Asset Name | Location / Resource Identifier | CIA Classification (C / I / A) | Primary Existing Protections |
| :--- | :--- | :--- | :--- | :--- |
| **A-01** | **AWS IAM OIDC & Break-Glass Roles** | `*-github-cicd-role`, `*-mlops-service-role`, `AtlasIDP-BreakGlassAdmin`, `OrganizationAccountAccessRole` | **Critical / Critical / High** | OIDC `aud`/`sub` claims, 3600s max session, IRSA/Pod Identity scoping, hardware MFA on break-glass role. |
| **A-02** | **KMS CMKs & Secrets Manager DB Secrets** | `aws_kms_key.{s3,ecr,rds,monitoring,state,phase1}`, Aurora `manage_master_user_password` | **Critical / Critical / High** | Annual automatic rotation (`enable_key_rotation = true`), KMS key policy scoping (`database`, `monitoring`), Checkov `CKV_AWS_7`. |
| **A-03** | **Terraform Remote State & Lock Table** | `s3://atlasidp-terraform-state-ap-south-1`, DynamoDB `atlasidp-terraform-locks` | **Critical / Critical / High** | SSE-KMS, `BucketOwnerEnforced`, `prevent_destroy = true`, versioning, HTTPS-only bucket policy, DynamoDB PITR & KMS SSE. |
| **A-04** | **Aurora PostgreSQL Global Database & DynamoDB** | `atlasidp-global-db` / `atlasidp-prod-global-db`, `atlasidp-metadata` | **High / Critical / Critical** | Private subnets, `publicly_accessible = false`, `rds.force_ssl = 1`, IAM DB auth, KMS storage encryption, `deletion_protection = true` (prod/primary/DR). |
| **A-05** | **S3 Model Artifacts Buckets** | `atlasidp-model-artifacts-{mumbai,sydney}-<acct>` | **High / Critical / High** | KMS CMK encryption, CRR, Public Access Block (all 4 true), versioning, SCP `deny-public-s3-and-unencrypted.json`. |
| **A-06** | **Amazon ECR Container Images** | `atlasidp/platform`, `atlasidp/prod/platform` (`ap-south-1` & `ap-southeast-2`) | **Medium / Critical / High** | `IMMUTABLE` tags, `scan_on_push = true`, KMS encryption, Trivy `CRITICAL,HIGH` pre-push gate, Kyverno ECR-only enforcement. |
| **A-07** | **GitHub Source, CI Workflows & GitOps Manifests** | `.github/workflows/*.yml`, `infrastructure/`, `gitops/` | **Medium / Critical / High** | PR gates (`terraform-pr.yml`, `mlops-ci.yml` verified green on Public GitHub Actions runs `48569945008`/`48569936237`), Code Scanning SARIF, Secret Scanning + Push Protection, `.github/CODEOWNERS`, `production` environment approval gate, and `main` branch protection. |
| **A-08** | **EKS Control Plane, etcd & Worker Nodes** | `atlasidp-mumbai-eks`, `atlasidp-sydney-eks`, `kind-atlasidp-local` | **High / Critical / Critical** | `endpoint_public_access = false` (module default + envs), 5 control-plane log types, KMS etcd secrets encryption, `aws_launch_template.node` enforcing IMDSv2 (`http_tokens = "required"`, `hop_limit = 1`), and Kyverno `5/5` `ValidatingPolicy` `Enforce` + PSA `restricted`. |
| **A-09** | **Backstage Portal & Golden Path Template** | `platform/backstage/`, `platform/templates/mlops-service/` | **Medium / High / Medium** | Strict parameter schema (`template.yaml`), non-root hardened service skeleton, catalog ownership (`Group` entities). |
| **A-10** | **Security & SLO Observability Telemetry** | Organization CloudTrail, VPC Flow Logs, GuardDuty, Security Hub, Prometheus/Grafana | **High / Critical / High** | Centralized `Security` account aggregation, KMS-encrypted monitoring logs, multi-window SLO burn-rate alerts (`slo-alerts.yaml`). |

---

## 4. Threat Actors

| Actor ID | Threat Actor | Motivation | Entry Vector & Access Level | Capability | Targeted Boundaries |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TA-1** | **External Unauthenticated Attacker** | Service disruption, cryptomining, model/data exfiltration | Public internet endpoints (ALB `/predict`, misconfigured public S3 or EKS APIs) | Moderate–High | **TB-1, TB-5, TB-6** |
| **TA-2** | **Supply Chain / Upstream Dependency Attacker** | Persistent backdoor across clusters via poisoned base images or packages | PyPI dependencies (`requirements.txt`), base images (`python:3.12-slim`), GitHub Actions third-party actions, container registries | High | **TB-3, TB-4, TB-5** |
| **TA-3** | **Compromised Developer / Malicious Insider** | Privilege escalation, unreviewed Terraform changes, secret exfiltration | Valid GitHub PR/repo access, Backstage template inputs, or `kubectl` developer credentials | Moderate–High | **TB-1, TB-2, TB-3, TB-7** |
| **TA-4** | **Compromised Pod / Workload Process (RCE)** | Lateral movement from FastAPI container to host node or AWS APIs | Application vulnerability in `mlops-service` / compromised container runtime | Moderate–High | **TB-5, TB-6** |
| **TA-5** | **Compromised CI/CD Runner or GitHub Token** | Unauthorized AWS deployments, poisoned ECR images, rogue GitOps commits | Malicious PR script execution, leaked `GITHUB_TOKEN` / `GITOPS_TOKEN`, OIDC `sub` abuse | High | **TB-2, TB-3, TB-4** |
| **TA-6** | **Misconfigured Automation / Rogue Account Admin** | Disabling guardrails, regional sprawl, or unintended production failover | Member account admin privileges or unauthorized invocation of `dr-failover.sh` / FIS | Moderate | **TB-6, TB-7** |

---

## 5. Security Assumptions & Environmental Caveats

1. **GitHub OIDC & Branch Protection Integrity**: AtlasIDP's zero-static-key CI/CD model assumes GitHub's OIDC token issuer (`token.actions.githubusercontent.com`) cryptographically signs unmodified `aud` and `sub` claims, and that repository branch protection on `main` + `production` environment approvals are configured on the remote GitHub repository before production AWS roles are activated.
2. **Local vs. Production Backstage Authentication**: `platform/backstage/app-config.yaml` currently configures `auth.providers.guest: {}` and `http://localhost:7007` strictly for zero-cost local development. Prior to exposing Backstage in `Shared Services`, authentication must switch to enterprise SSO / GitHub OAuth with RBAC enforcement.
3. **Private Network Reachability for EKS & Aurora**: Environment variables default `eks_endpoint_public_access = false` and `publicly_accessible = false` for Aurora. Administrative access and Argo CD hub reconciliation assume private connectivity (Transit Gateway, VPN, or private bastion/runner).
4. **Repository State vs. Live Cloud Enforcement**: Static IaC (`infrastructure/`), SCPs (`security/scp/`), and Kyverno manifests (`security/kyverno/`) are authored in-repo (with Kyverno `v1.20.0` `5/5` policies verified live on `kind-atlasidp-local`), while live AWS account services (Organizations SCP attachments, GuardDuty, Security Hub, AWS Config, Organization CloudTrail) remain pending activation per the zero-cost phase gate in [PROJECT_STATUS.md](PROJECT_STATUS.md).
5. **Checkov Hard-Fail Controls**: All 16 `hard-fail-on` checks in `security/checkov/.checkov.yaml` (including `CKV_AWS_37` control-plane logging, `CKV_AWS_58` EKS secrets encryption, `CKV_AWS_79`/`341` IMDSv2 launch template, `CKV_AWS_158` CloudWatch log KMS encryption, and `CKV_AWS_7` KMS rotation) pass with Checkov exit code `0` (`725` passed, `43` non-hard-fail advisory checks remaining) and Trivy reports `0` Terraform/K8s/GitOps misconfigurations (details in [STRIDE_ANALYSIS.md](STRIDE_ANALYSIS.md) and [COMPLIANCE_REPORT.md](COMPLIANCE_REPORT.md)).
