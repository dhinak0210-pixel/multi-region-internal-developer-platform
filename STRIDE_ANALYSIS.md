# Detailed STRIDE Threat Analysis — AtlasIDP

> **Scope**: Per-trust-boundary **STRIDE** analysis (**S**poofing, **T**ampering, **R**epudiation, **I**nformation Disclosure, **D**enial of Service, **E**levation of Privilege) across all seven trust boundaries defined in [THREAT_MODEL.md](THREAT_MODEL.md), extending the baseline threat matrix in [docs/threat-model/stride.md](docs/threat-model/stride.md).
> Every finding specifies **Severity**, **Impact**, **Remediation**, and a **Verification Command**.

---

## 1. STRIDE Coverage Matrix by Trust Boundary

| Trust Boundary | Spoofing | Tampering | Repudiation | Information Disclosure | Denial of Service | Elevation of Privilege | Baseline Anchor IDs |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **TB-1: External & Developer Edge** | `TB1-S1` | `TB1-T1` | `TB1-R1` | `TB1-I1` | `TB1-D1` | — | — |
| **TB-2: Backstage & Catalog DB** | `TB2-S1` | `TB2-T1` | `TB2-R1` | `TB2-I1` | — | `TB2-E1` | — |
| **TB-3: GitHub & CI/CD OIDC** | `TB3-S1` (`T-S1`) | `TB3-T1` (`T-T3`) | `TB3-R1` | `TB3-I1` | — | `TB3-E1` | `T-S1`, `T-T3` |
| **TB-4: ECR & GitOps Supply Chain** | — | `TB4-T1` (`T-T1`) | `TB4-R1` | `TB4-I1` | `TB4-D1` | — | `T-T1` |
| **TB-5: EKS Control Plane & Pod Runtime** | `TB5-S1` (`T-S2`) | `TB5-T1` (`T-T2`) | — | `TB5-I1` | `TB5-D1` (`T-D1`) | `TB5-E1` | `T-S2`, `T-T2`, `T-D1` |
| **TB-6: Regional Data & Cross-Region CRR** | — | `TB6-T1` | `TB6-R1` | `TB6-I1` (`T-I1`), `TB6-I2` (`T-I2`) | `TB6-D1` | — | `T-I1`, `T-I2` |
| **TB-7: AWS Organizations & Security Perimeter** | `TB7-S1` | `TB7-T1` | `TB7-R1` (`T-R1`) | — | `TB7-D1` | `TB7-E1` (`T-E1`) | `T-R1`, `T-E1` |

---

## 2. Detailed Findings by Trust Boundary

---

### TB-1: External Internet / Developer Browser <-> Edge & Portal Perimeter

#### `TB1-S1` — Unauthenticated Backstage Guest Session & Ingress Spoofing
- **Category:** Spoofing
- **Severity:** High *(Medium in isolated localhost-only mode; Critical if exposed externally)*
- **Current Posture:** `platform/backstage/app-config.yaml` currently configures `auth.providers.guest: {}` and `http://localhost:7007` for local development.
- **Impact:** Any user able to reach Backstage network port `7007` can impersonate a developer without identity verification, browse the service catalog, and invoke Scaffolder templates.
- **Remediation:** Keep local Backstage bound to `localhost` during zero-cost local development; prior to deploying Backstage in the AWS `Shared Services` account, replace `auth.providers.guest` with GitHub OAuth / enterprise OIDC SSO, enforce HTTPS TLS termination on ALB, and enable Backstage RBAC mapped to the 10 catalog `Group` entities in `platform/backstage/catalog-entities.yaml`.
- **Verification Command:**
  ```bash
  grep -n -A3 "auth:" platform/backstage/app-config.yaml && grep -n "baseUrl:" platform/backstage/app-config.yaml
  ```

#### `TB1-T1` — Cleartext HTTP Tampering & Malformed Inference Payload Injection
- **Category:** Tampering
- **Severity:** High
- **Current Posture:** `applications/mlops-service/app/main.py` validates `PredictRequest.features` with Pydantic (`list[float]`, `min_length=1`), while ALB HTTPS enforcement is configured at AWS deployment time.
- **Impact:** Plaintext HTTP transport allows man-in-the-middle request/response manipulation, and unbounded input lists or unvalidated payloads could skew scoring outputs or trigger unhandled exceptions.
- **Remediation:** Enforce HTTPS-only listeners (`HTTP -> HTTPS 301` redirect) and AWS WAFv2 rate/payload inspection on primary/DR ALBs; add an explicit `max_length` upper bound to `PredictRequest.features` in `applications/mlops-service/app/main.py`.
- **Verification Command:**
  ```bash
  grep -n "PredictRequest" -A5 applications/mlops-service/app/main.py
  ```

#### `TB1-R1` — Missing Edge Client Attribution on Inference Requests
- **Category:** Repudiation
- **Severity:** Medium
- **Current Posture:** FastAPI `record_metrics` middleware emits aggregate Prometheus counters (`http_requests_total`) and histograms (`http_request_duration_seconds`) without structured request IDs or authenticated caller logs.
- **Impact:** During abusive traffic or security investigation at `TB-1`, operators cannot correlate malicious `/predict` payloads back to a source IP, trace ID, or API consumer identity.
- **Remediation:** Enable ALB access logs to a KMS-encrypted S3 bucket in `Shared Services`/`Security`, propagate `X-Request-ID` / OpenTelemetry trace headers (`otel-collector.yaml`), and emit structured JSON access logs in `mlops-service`.
- **Verification Command:**
  ```bash
  grep -n "record_metrics" -A12 applications/mlops-service/app/main.py
  ```

#### `TB1-I1` — Internal Health Metadata & Verbose Error Leakage
- **Category:** Information Disclosure
- **Severity:** Low
- **Current Posture:** `applications/mlops-service/app/health.py` returns `SERVICE_NAME` and `AWS_REGION` on `/health`, and FastAPI `/docs` / `/openapi.json` are enabled by default.
- **Impact:** Exposes internal service naming, region topology, and API schema details to unauthenticated edge scanners for reconnaissance.
- **Remediation:** Disable Swagger/OpenAPI endpoints (`docs_url=None, redoc_url=None`) when `ENVIRONMENT=production` and restrict `/metrics` ingress to internal cluster/monitoring CIDR paths via ALB/Ingress rules.
- **Verification Command:**
  ```bash
  grep -n "FastAPI(" -A5 applications/mlops-service/app/main.py && cat applications/mlops-service/app/health.py
  ```

#### `TB1-D1` — Volumetric Flood or Oversized Feature Vector Exhausting FastAPI Workers
- **Category:** Denial of Service
- **Severity:** High
- **Current Posture:** `mlops-inference-api` limits pods to `2000m` CPU / `4Gi` RAM (`mlops-rollout.yaml`), and Route 53 + Argo Rollouts monitor 5xx/p95 latency SLOs (`analysis-template.yaml`).
- **Impact:** Unthrottled POST floods or multi-megabyte `features` arrays to `/predict` can saturate uvicorn worker threads, breach the `p95 <= 350 ms` canary gate / `< 500 ms` SLO, and exhaust the `0.1%` 30-day error budget.
- **Remediation:** Attach AWS WAFv2 rate-based rules + body-size inspection on the ALB (in `us-east-1` / regional ALB), cap `PredictRequest.features` `max_length`, and configure HorizontalPodAutoscaler within `ResourceQuota` bounds.
- **Verification Command:**
  ```bash
  grep -n "max_length\|min_length" applications/mlops-service/app/main.py && grep -n "p95-latency-seconds" -A12 gitops/rollouts/analysis-template.yaml
  ```

---

### TB-2: Backstage Developer Portal <-> GitHub & Catalog Database

#### `TB2-S1` — Compromised Scaffolder GitHub Integration Identity
- **Category:** Spoofing
- **Severity:** High
- **Current Posture:** `platform/backstage/app-config.yaml` uses `${GITHUB_TOKEN}` for `integrations.github` and `${POSTGRES_PASSWORD}` in `platform/backstage/docker-compose.yaml`.
- **Impact:** If `GITHUB_TOKEN` is overly broad (classic PAT instead of fine-grained GitHub App) or leaked, an attacker can spoof Backstage to create unauthorized repositories or push commits across GitHub organization repos.
- **Remediation:** Replace personal access tokens with a least-privilege GitHub App installation scoped strictly to target service repositories (`contents: write`, `pull_requests: write`, `administration: write` only where repo creation is required) with short-lived installation tokens.
- **Verification Command:**
  ```bash
  grep -n -A5 "integrations:" platform/backstage/app-config.yaml
  ```

#### `TB2-T1` — Scaffolder Parameter Injection & Arbitrary Host Publishing
- **Category:** Tampering
- **Severity:** Medium
- **Current Posture:** `platform/templates/mlops-service/template.yaml` enforces regex `^[a-z0-9-]+$` on `service_name`, strict `enum` lists on `environment`, `aws_region`, `application_type`, `deployment_strategy`, and `allowedHosts: ["github.com"]` on `publish:github`.
- **Impact:** Unvalidated template inputs (`team_name`, `cpu_limit`, `memory_limit` lack regex constraints) could generate invalid Kubernetes YAML or oversized pod resource limits in scaffolded repos.
- **Remediation:** Add JSON Schema `pattern` constraints to `team_name` (`^[a-z0-9-]+$`), `cpu_limit` (`^[0-9]+(m)?$`), and `memory_limit` (`^[0-9]+(Mi|Gi)$`) in `platform/templates/mlops-service/template.yaml` and enforce `CODEOWNERS` review on generated repositories.
- **Verification Command:**
  ```bash
  grep -n -E "service_name:|team_name:|cpu_limit:|memory_limit:|allowedHosts" -A5 platform/templates/mlops-service/template.yaml
  ```

#### `TB2-R1` — Shared Scaffolder Commit Author Obscuring Engineer Attribution
- **Category:** Repudiation
- **Severity:** Medium
- **Current Posture:** `platform/backstage/app-config.yaml` commits scaffolded repos as static `AtlasIDP Scaffolder <scaffolder@atlasidp.internal>`.
- **Impact:** When multiple engineers scaffold services concurrently, Git history alone does not identify which authenticated user triggered repository creation or catalog registration.
- **Remediation:** Enable Backstage audit logging (`@backstage/plugin-audit-log` / backend structured logs) shipping to CloudWatch/SIEM and embed the authenticated requester's identity (`user.entityRef`) in the initial commit message and `catalog-info.yaml` annotations.
- **Verification Command:**
  ```bash
  grep -n -A4 "scaffolder:" platform/backstage/app-config.yaml
  ```

#### `TB2-I1` — Exposure of `GITHUB_TOKEN` or Backstage PostgreSQL Credentials
- **Category:** Information Disclosure
- **Severity:** Critical
- **Current Posture:** `platform/backstage/docker-compose.yaml` injects `GITHUB_TOKEN` via environment variable and defaults local dev `POSTGRES_USER`/`POSTGRES_PASSWORD` to `backstage:backstage`.
- **Impact:** Disclosure of `GITHUB_TOKEN` or weak default database credentials compromises GitHub organization repositories and allows tampering with Backstage catalog entity definitions.
- **Remediation:** Enforce unique high-entropy passwords via `.env` (gitignored) even locally; in AWS deployment, store Backstage DB credentials and GitHub App private keys in AWS Secrets Manager encrypted with KMS CMK and scan repository history continuously with Trivy secret scanner and GitHub Push Protection.
- **Verification Command:**
  ```bash
  trivy fs --scanners secret --severity CRITICAL,HIGH platform/backstage/
  ```

#### `TB2-E1` — Unauthorized Registration of Arbitrary Catalog Components
- **Category:** Elevation of Privilege
- **Severity:** Medium
- **Current Posture:** `platform/backstage/app-config.yaml` restricts entity kinds (`rules.allow`), and `catalog-entities.yaml` defines 10 owning `Group` entities, but Backstage permissions plugin is not yet configured alongside `guest` auth.
- **Impact:** An unauthenticated or low-privilege user could register unverified external locations or modify component ownership metadata to trigger unauthorized notifications or mislead operators.
- **Remediation:** Enable Backstage Permission Framework policies restricting `catalog:entity:create/delete` and `scaffolder:task:create` to authenticated members of the 10 platform/product groups.
- **Verification Command:**
  ```bash
  grep -n "kind: Group" -A4 platform/backstage/catalog-entities.yaml
  ```

---

### TB-3: GitHub Repository & GitHub Actions Runner <-> AWS IAM & Remote State (OIDC Boundary)

#### `TB3-S1` (`T-S1`) — Stolen Static Keys or Over-Permissive OIDC `sub` Claim Spoofing CI Identity
- **Category:** Spoofing
- **Severity:** Critical *(Mitigated in IaC)*
- **Current Posture:** `infrastructure/modules/iam/main.tf` implements `aws_iam_openid_connect_provider.github` (`aud: sts.amazonaws.com`) and `.github/workflows/mlops-ci.yml` uses `aws-actions/configure-aws-credentials@v4` with zero static IAM keys; `infrastructure/modules/iam/variables.tf` restricts default `github_allowed_refs` strictly to `ref:refs/heads/main`, `environment:dev`, `environment:staging`, and `environment:production` (`"pull_request"` removed).
- **Impact:** If a repository allows PR runs from forks or untrusted branches to assume a role permitting `"pull_request"` in `token.actions.githubusercontent.com:sub`, an attacker can mint short-lived STS tokens for ECR push and Terraform state modification.
- **Remediation:** Remove `"pull_request"` from `github_allowed_refs` for any write/deploy IAM role (`github-cicd-role`); restrict production role trust policies strictly to `repo:<org>/<repo>:environment:production` and `ref:refs/heads/main`, and verify zero static IAM user access keys exist across all accounts via IAM Access Analyzer.
- **Verification Command:**
  ```bash
  grep -n -A10 "github_allowed_refs" infrastructure/modules/iam/variables.tf && grep -rn "AWS_ACCESS_KEY_ID" .github/ platform/ || echo "No static AWS keys found"
  ```

#### `TB3-T1` (`T-T3`) — Malicious PR Tampering with Terraform IaC or CI Workflows
- **Category:** Tampering
- **Severity:** High
- **Current Posture:** `.github/workflows/terraform-pr.yml` runs `terraform fmt -check`, `terraform validate`, and Checkov (`soft_fail: false`) on PRs touching `infrastructure/**`.
- **Impact:** Without GitHub branch protection and `CODEOWNERS` enforcement on `.github/workflows/**` and `security/**`, a compromised contributor could alter `.checkov.yaml` (`skip-check`) or workflow steps in a PR to deploy unencrypted or public cloud resources.
- **Remediation:** Enforce GitHub branch protection rules on `main` requiring peer review, `cloud-security` `CODEOWNERS` approval on `security/**`, `.github/workflows/**`, and `infrastructure/modules/iam/**`, and mandatory passing status checks (`Terraform Format Check`, `Terraform Validate`, `Checkov IaC Security Scan`, `Docker Build & Trivy Scan`).
- **Verification Command:**
  ```bash
  checkov --config-file security/checkov/.checkov.yaml -d infrastructure --output cli --compact
  ```

#### `TB3-R1` — Unaudited OIDC Role Assumptions or Remote Terraform State Edits
- **Category:** Repudiation
- **Severity:** Medium
- **Current Posture:** `.github/workflows/mlops-ci.yml` passes `role-session-name: GitHubActions-MLOps-CI-${{ github.run_id }}`, and `backend-bootstrap/main.tf` enables S3 versioning on `atlasidp-terraform-state-ap-south-1`.
- **Impact:** Without centralized Organization CloudTrail + S3 data-event logging on the Terraform state bucket, investigators cannot reconstruct who read/modified `.tfstate` or invoked `AssumeRoleWithWebIdentity` beyond default 90-day CloudTrail event history.
- **Remediation:** Enable multi-region Organization CloudTrail with S3 Object-level Data Events on `atlasidp-terraform-state-ap-south-1`, KMS encryption, and log file validation (`--enable-log-file-validation`), shipping logs to the `Security` account.
- **Verification Command:**
  ```bash
  grep -n "role-session-name" .github/workflows/mlops-ci.yml platform/templates/mlops-service/skeleton/.github/workflows/deploy.yml
  ```

#### `TB3-I1` — Secret Exposure via Terraform State or Unfiltered CI Logs
- **Category:** Information Disclosure
- **Severity:** High
- **Current Posture:** `platform/terraform/backend-bootstrap/main.tf` protects state with KMS CMK (`aws_kms_key.state`), `BucketOwnerEnforced`, Public Access Block, and TLS/encryption bucket policy; `database/main.tf` uses `manage_master_user_password = true` when `master_password == null`.
- **Impact:** Any IAM principal granted `s3:GetObject` on the state bucket plus `kms:Decrypt` could inspect sensitive resource attributes if plaintext secrets are passed into Terraform variables.
- **Remediation:** Never pass plaintext `db_master_password` in `.tfvars`; rely exclusively on `manage_master_user_password = true` (Secrets Manager) and restrict `s3:GetObject` + `kms:Decrypt` on `atlasidp-terraform-state-ap-south-1` to dedicated infrastructure CD pipelines and platform admins.
- **Verification Command:**
  ```bash
  grep -n "manage_master_user_password\|master_password" infrastructure/modules/database/main.tf
  ```

#### `TB3-E1` — CI/CD GitOps Write Token Bypassing Main Branch Protections
- **Category:** Elevation of Privilege
- **Severity:** High
- **Current Posture:** `gitops-tag-bump` in `.github/workflows/mlops-ci.yml` uses `permissions: contents: write` to push directly to `main`, and skeleton `deploy.yml` falls back to `secrets.GITOPS_TOKEN || secrets.GITHUB_TOKEN` with force-pushed prod tags (`git push -f`).
- **Impact:** If `GITHUB_TOKEN` / `GITOPS_TOKEN` push access bypasses protected `main` rules or an attacker gains code execution in `build-and-scan` / `update-gitops`, they can commit arbitrary Kubernetes manifests to `gitops/` for immediate Argo CD reconciliation.
- **Remediation:** Separate application CI (`push-to-ecr`) from GitOps deployment PRs (`pull-request` automation rather than direct push to `main`), or lock direct `gitops-tag-bump` pushes exclusively behind a scoped GitHub App token allowed only after `production` environment manual approval; remove `git push -f` on production release tags and make `prod-*` tags protected/immutable.
- **Verification Command:**
  ```bash
  grep -n -A12 "gitops-tag-bump:" .github/workflows/mlops-ci.yml
  ```

---

### TB-4: Container Registry & GitOps Supply Chain <-> EKS Control Plane

#### `TB4-T1` (`T-T1`) — Untrusted Registry Image or Mutable `:latest` Tag Tampering
- **Category:** Tampering
- **Severity:** Critical *(Mitigated in GitOps overlays & ApplicationSet)*
- **Current Posture:** `infrastructure/modules/ecr/main.tf` enforces `image_tag_mutability = "IMMUTABLE"`, `scan_on_push = true`, and KMS encryption; `security/kyverno/restrict-image-registry-and-tag.yaml` blocks non-ECR registries and `:latest`. `gitops/argocd/mlops-application.yaml` now points `path: "gitops/clusters/{{.overlay}}"` (`mumbai` / `sydney`, `namespace: mlops-production`) which rewrite base `ghcr.io` references to `*.dkr.ecr.<region>.amazonaws.com/atlasidp/platform` before cluster sync, while `applications/mlops-service/k8s/deployment.yaml` uses local `mlops-service:0.1.0` strictly for Kind testing.
- **Impact:** Deploying the raw `gitops/rollouts` path (as currently referenced by `gitops/argocd/mlops-application.yaml` `path: gitops/rollouts`) instead of the regional Kustomize overlays (`gitops/clusters/mumbai` / `sydney`) pulls from `ghcr.io` rather than KMS-encrypted ECR and triggers Kyverno rejection.
- **Remediation:** Point Argo CD `ApplicationSet` (`gitops/argocd/mlops-application.yaml`) to `gitops/clusters/{{.overlay}}` (`mumbai` / `sydney`) instead of unpatched `gitops/rollouts`, and pin images by `@sha256:` digest produced by `push-to-ecr` (`needs.push-to-ecr.outputs.image_digest`).
- **Verification Command:**
  ```bash
  grep -n "path:\|image:" gitops/argocd/mlops-application.yaml gitops/rollouts/mlops-rollout.yaml gitops/clusters/mumbai/kustomization.yaml
  ```

#### `TB4-R1` — Unsigned Container Artifacts Without Provenance Attestation
- **Category:** Repudiation
- **Severity:** Medium
- **Current Posture:** `.github/workflows/mlops-ci.yml` tags images with `v1.4.<run_number>-<short_sha>` and records `imageDigest` in `GITHUB_STEP_SUMMARY`, but images are not cryptographically signed (Cosign/Notation).
- **Impact:** Without cryptographic image signatures verified at EKS admission, cluster operators cannot independently prove that an image digest in ECR originated from an unmodified GitHub Actions `main` build.
- **Remediation:** Sign pushed ECR digests in `push-to-ecr` via keyless Sigstore `cosign` (backed by GitHub OIDC) and enforce a Kyverno `verifyImages` rule matching the GitHub workflow issuer/subject.
- **Verification Command:**
  ```bash
  grep -n -A15 "Tag and push immutable image to ECR" .github/workflows/mlops-ci.yml
  ```

#### `TB4-I1` — Deployment of Images Containing `CRITICAL` / `HIGH` Vulnerabilities
- **Category:** Information Disclosure
- **Severity:** High
- **Current Posture:** `.github/workflows/mlops-ci.yml` gates ECR pushes on `aquasecurity/trivy-action@0.28.0` (`severity: CRITICAL,HIGH`, `ignore-unfixed: true`, `exit-code: "1"`), and `ecr/main.tf` enables `scan_on_push = true`.
- **Impact:** Newly disclosed CVEs in `python:3.12-slim` or `requirements.txt` after initial build could expose running inference pods to remote exploitation or memory disclosure until rebuilt.
- **Remediation:** Enable Amazon Inspector Enhanced Scanning on ECR repositories (replacing basic `scan_on_push`) for continuous OS/Python CVE re-evaluation, plus scheduled nightly Trivy workflow rebuilds.
- **Verification Command:**
  ```bash
  trivy image --severity CRITICAL,HIGH --ignore-unfixed mlops-service:0.1.0
  ```

#### `TB4-D1` — Argo CD Automated `prune: true` or ECR CRR Lag Disrupting Failover
- **Category:** Denial of Service
- **Severity:** Medium
- **Current Posture:** `gitops/argocd/mlops-application.yaml` enables `automated.prune: true`, `selfHeal: true`, `allowEmpty: false`. ECR CRR replicates asynchronously from `ap-south-1` to `ap-southeast-2`.
- **Impact:** A bad commit removing manifests in GitOps immediately prunes live workloads across both Mumbai and Sydney clusters; similarly, ECR replication lag during a sudden primary outage could cause `ImagePullBackOff` in Sydney if the newly bumped tag hasn't finished replicating.
- **Remediation:** Verify target image presence in `ap-southeast-2` ECR (`aws ecr describe-images --region ap-southeast-2`) inside `mlops-ci.yml` before `gitops-tag-bump` updates `gitops/clusters/sydney/kustomization.yaml`, and disable `automated.prune` or add Argo CD sync waves/notifications for production deletions.
- **Verification Command:**
  ```bash
  grep -n -A10 "syncPolicy:" gitops/argocd/mlops-application.yaml
  ```

---

### TB-5: Kubernetes Control Plane & Host Node <-> Pod / Container Runtime Boundary

#### `TB5-T1` (`T-T2`) — Privileged Container Escape or Writable Root Filesystem Tampering
- **Category:** Tampering
- **Severity:** Critical *(Mitigated locally & in manifests)*
- **Current Posture:** `security/kyverno/require-non-root.yaml` and `require-security-context.yaml` enforce `runAsNonRoot: true`, `privileged: false`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, and `seccompProfile.type: RuntimeDefault`. `applications/mlops-service/k8s/deployment.yaml` sets `readOnlyRootFilesystem: true` (with `/tmp` `emptyDir`), `seccompProfile: RuntimeDefault`, and `automountServiceAccountToken: false` (`0` Trivy findings), cluster overlays patch `gitops/rollouts/mlops-rollout.yaml`, and all `5/5` Kyverno `ValidatingPolicy` rules are installed and enforced on `kind-atlasidp-local`.
- **Impact:** A compromised FastAPI process running with a writable root filesystem (`readOnlyRootFilesystem: false`) or deployed into a cluster without active Kyverno admission webhooks can drop malicious binaries onto disk or exploit kernel privileges for node escape.
- **Remediation:** Update `applications/mlops-service/k8s/deployment.yaml` to set `readOnlyRootFilesystem: true` (matching `helm/mlops/templates/deployment.yaml` and `compliant-test-pod.yaml`) with an `emptyDir` mount on `/tmp`, tighten `require-non-root.yaml` so `runAsNonRoot: true` is mandatory rather than optional `=(securityContext)`, and install Kyverno on `kind-atlasidp-local` and all EKS clusters.
- **Verification Command:**
  ```bash
  trivy fs --scanners misconfig --severity CRITICAL,HIGH applications/mlops-service/k8s/deployment.yaml && kubectl apply -f security/kyverno/examples/non-compliant-test-pod.yaml --dry-run=server
  ```

#### `TB5-S1` (`T-S2`) — EC2 IMDSv1 SSRF Credential Theft from Worker Node Role
- **Category:** Spoofing
- **Severity:** High *(Mitigated in IaC)*
- **Current Posture:** `docs/threat-model/stride.md` specifies IMDSv2 (`HttpPutResponseHopLimit=1`) and IRSA/Pod Identity, and `infrastructure/modules/eks/main.tf` now provisions `aws_launch_template.node` enforcing `metadata_options { http_endpoint = "enabled", http_tokens = "required", http_put_response_hop_limit = 1 }` plus KMS-encrypted EBS root volumes (`CKV_AWS_79` and `CKV_AWS_341` pass Checkov `hard-fail-on`).
- **Impact:** By default on EKS managed node groups without a custom launch template (`hop_limit = 2` and optional IMDSv1), any SSRF or RCE inside a container can query `http://169.254.169.254/latest/meta-data/iam/security-credentials/` and assume the EC2 node's IAM role (`AmazonEKSWorkerNodePolicy`, `AmazonEKS_CNI_Policy`, `AmazonEC2ContainerRegistryReadOnly`).
- **Remediation:** Add an `aws_launch_template` resource to `infrastructure/modules/eks/main.tf` with `metadata_options { http_endpoint = "enabled", http_tokens = "required", http_put_response_hop_limit = 1 }` attached to `aws_eks_node_group.this`, and verify via Checkov `CKV_AWS_79` / `CKV_AWS_341`.
- **Verification Command:**
  ```bash
  grep -n "launch_template\|metadata_options\|http_tokens" infrastructure/modules/eks/main.tf || echo "GAP: IMDSv2 launch template not yet configured in modules/eks/main.tf"
  ```

#### `TB5-I1` — Unrestricted Pod-to-Pod Lateral Movement & ServiceAccount Token Abuse
- **Category:** Information Disclosure
- **Severity:** High
- **Current Posture:** `helm/mlops/templates/deployment.yaml` and `compliant-test-pod.yaml` set `automountServiceAccountToken: false`, whereas `applications/mlops-service/k8s/deployment.yaml` and `gitops/rollouts/mlops-rollout.yaml` omit `automountServiceAccountToken: false`, and no Kubernetes `NetworkPolicy` manifests exist in `gitops/`.
- **Impact:** A compromised pod can read its mounted `/var/run/secrets/kubernetes.io/serviceaccount/token` to query the Kubernetes API or scan cluster services (`prometheus-operated.monitoring`, `argocd`, `kube-system`) laterally across namespaces.
- **Remediation:** Set `automountServiceAccountToken: false` on all workloads not consuming Kubernetes/IRSA tokens (`mlops-service/k8s/deployment.yaml`, `mlops-rollout.yaml` when IRSA is unused), and deploy default-deny ingress/egress `NetworkPolicy` manifests in `gitops/clusters/{mumbai,sydney}/` permitting only ALB ingress, DNS (`53`), Prometheus scrape (`8000`/`8080`), OTLP (`4317`/`4318`), and AWS VPC CIDR/endpoints.
- **Verification Command:**
  ```bash
  grep -rn "automountServiceAccountToken\|NetworkPolicy" applications/ gitops/ security/
  ```

#### `TB5-D1` (`T-D1`) — Container Resource Exhaustion & Default Quota Deletion
- **Category:** Denial of Service
- **Severity:** Medium
- **Current Posture:** `security/kyverno/require-resource-limits.yaml` enforces container CPU/memory requests and limits, `security/kyverno/require-namespace-quota.yaml` auto-generates and protects `default-resource-quota` against deletion, and `gitops/clusters/{mumbai,sydney}/resource-quota.yaml` sets `ResourceQuota` + `LimitRange`.
- **Impact:** Without Kyverno enforcement active, a single runaway container or deployment storm can consume all node memory (`OOMKill` cascade) and evict co-located monitoring or Ingress controllers.
- **Remediation:** Apply all 5 policies in `security/kyverno/` with `validationFailureAction: Enforce`, configure PriorityClass tiers for system add-ons (`kyverno`, `argocd`, `monitoring`), and bound managed node groups (`max_size` in `infrastructure/modules/eks/variables.tf`).
- **Verification Command:**
  ```bash
  kubectl get clusterpolicy require-resource-limits require-namespace-quota && kubectl get resourcequota,limitrange -A
  ```

#### `TB5-E1` — Host Namespace Sharing, Capabilities Retention, or Missing Seccomp Profile
- **Category:** Elevation of Privilege
- **Severity:** High
- **Current Posture:** `security/kyverno/require-security-context.yaml` mandates `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, and `seccompProfile.type: RuntimeDefault`; `gitops/clusters/{mumbai,sydney}/namespace.yaml` applies PSA `enforce: restricted`. Note that `gitops/argocd/mlops-application.yaml` sets `CreateNamespace=true` targeting `mlops-serving` without explicitly applying PSA `restricted` labels if the namespace didn't pre-exist.
- **Impact:** If Argo CD auto-creates `mlops-serving` without `pod-security.kubernetes.io/enforce: restricted` labels, PSA alone will not block non-restricted pods (leaving enforcement entirely to Kyverno).
- **Remediation:** Manage `mlops-serving` / `mlops-production` `Namespace` manifests explicitly with `pod-security.kubernetes.io/enforce: restricted` labels (as done in `gitops/clusters/mumbai/namespace.yaml`) and keep Kyverno `require-security-context` active.
- **Verification Command:**
  ```bash
  grep -n "pod-security.kubernetes.io" gitops/clusters/mumbai/namespace.yaml gitops/clusters/sydney/namespace.yaml
  ```

---

### TB-6: EKS Workload Pod <-> Regional AWS Data Services & Cross-Region Replication

#### `TB6-I1` (`T-I1`) — Public S3 Exposure, Unencrypted Uploads, or Non-TLS Database/Storage Connections
- **Category:** Information Disclosure
- **Severity:** Critical
- **Current Posture:** `infrastructure/modules/s3-replication/main.tf` sets all 4 Public Access Block flags, SSE-KMS (`bucket_key_enabled = true`), and KMS-encrypted CRR; `security/scp/deny-public-s3-and-unencrypted.json` enforces TLS (`aws:SecureTransport`) and `AES256`/`aws:kms` on `PutObject`; `database/main.tf` enforces `rds.force_ssl = 1` and `publicly_accessible = false`.
- **Impact:** Publicly exposed S3 buckets or unencrypted `PutObject` calls leak proprietary ML model weights and training artifacts; unencrypted database wire traffic enables intra-VPC credential sniffing.
- **Remediation:** Maintain SCP attachment on all OUs (`Security`, `Shared Services`, `Workloads`), ensure `s3-replication` buckets attach a bucket policy denying `aws:SecureTransport: false` (matching `backend-bootstrap/main.tf` and `phase1-test-bucket/main.tf`) for defense-in-depth independent of SCPs, and keep `rds.force_ssl = 1`.
- **Verification Command:**
  ```bash
  checkov --config-file security/checkov/.checkov.yaml -d infrastructure/modules/s3-replication --check CKV_AWS_19,CKV_AWS_20,CKV_AWS_21,CKV_AWS_53,CKV_AWS_54,CKV_AWS_55,CKV_AWS_56,CKV_AWS_145
  ```

#### `TB6-I2` (`T-I2`) — EKS etcd Secrets, CloudWatch Logs & KMS Policy Misconfiguration
- **Category:** Information Disclosure
- **Severity:** High *(Mitigated in Terraform modules; verify in live AWS upon apply)*
- **Current Posture:** **Mitigated in Terraform**: `infrastructure/modules/eks/main.tf` now defines `aws_kms_key.eks` (with rotation and CloudWatch Logs policy), `kms_key_id` on `aws_cloudwatch_log_group.eks`, and `encryption_config { resources = ["secrets"] }` on `aws_eks_cluster.this` (`CKV_AWS_58`, `CKV_AWS_158`, and Trivy `AWS-0039` all pass). `infrastructure/modules/vpc/main.tf` encrypts `flow_logs` with `aws_kms_key.vpc_logs`, and `ecr/main.tf` + `s3-replication/main.tf` define explicit KMS key policies (`CKV2_AWS_64` passes). Remaining Checkov findings (`CKV_AWS_109`/`111`/`356`, `6` each) stem from standard `kms:*` root statements in `database` and `monitoring` CMK policies.
- **Impact:** Without KMS envelope encryption on EKS etcd secrets or CMK policies on log groups and artifact keys, a snapshot compromise or misconfigured IAM wildcard could expose Kubernetes secrets, container layers, or network flow metadata.
- **Remediation:** Preserve the KMS CMK configurations in `eks/main.tf`, `vpc/main.tf`, `ecr/main.tf`, and `s3-replication/main.tf`; reconcile `.checkov.yaml` comments where `CKV_AWS_38` and `CKV_AWS_58` labels were swapped and add `CKV_AWS_37` (EKS control plane logging) to `hard-fail-on`; optionally scope or document Checkov suppression for root KMS statements in `database/main.tf` and `monitoring/main.tf`.
- **Verification Command:**
  ```bash
  checkov --config-file security/checkov/.checkov.yaml -d infrastructure --check CKV_AWS_58,CKV_AWS_158,CKV2_AWS_64,CKV_AWS_7
  ```

#### `TB6-T1` — Database Deletion in Non-Prod or Unbounded IAM/Lifecycle Policies
- **Category:** Tampering
- **Severity:** High
- **Current Posture:** `infrastructure/modules/vpc/main.tf` now scopes `aws_iam_role_policy.flow_logs` strictly to `"${aws_cloudwatch_log_group.flow_logs.arn}:*"` (`CKV_AWS_290` & `CKV_AWS_355` pass) and `s3-replication/main.tf` adds `aws_s3_bucket_lifecycle_configuration.this` (`CKV2_AWS_61` passes). Remaining open findings are `CKV_AWS_139` (`db_deletion_protection = false` in `environments/staging/main.tf`) and `CKV2_AWS_8` (no AWS Backup plan resource attached to Aurora clusters).
- **Impact:** Accidental `terraform destroy` or operator error can delete staging Aurora data without protection, and lack of AWS Backup cross-account vaults limits immutable backup recovery against ransomware/account compromise.
- **Remediation:** Set `db_deletion_protection = true` in `infrastructure/environments/staging/variables.tf` (matching `mumbai`, `sydney`, and `production`), attach an `aws_backup_plan` / `aws_backup_selection` in `infrastructure/modules/database/main.tf` (`CKV2_AWS_8`), and retain scoped Flow Logs ARN policies.
- **Verification Command:**
  ```bash
  checkov --config-file security/checkov/.checkov.yaml -d infrastructure --check CKV_AWS_139,CKV_AWS_290,CKV_AWS_355,CKV2_AWS_8,CKV2_AWS_61
  ```

#### `TB6-R1` — Insufficient Audit Log Retention & Missing S3 Access / Aurora Query Logs
- **Category:** Repudiation
- **Severity:** Medium
- **Current Posture:** Live Checkov reports `CKV_AWS_338` (CloudWatch log retention `30`/`90` days `< 365` days across `eks`, `vpc`, `database`, `monitoring`), `CKV_AWS_18` (S3 server access logging disabled on `s3-replication`), and `CKV2_AWS_27` (PostgreSQL `log_statement` query logging not configured in `database/main.tf`).
- **Impact:** Forensic investigations spanning longer than 30–90 days lack VPC Flow Logs, EKS audit logs, and S3 object access logs; unauthorized SQL queries against Aurora cannot be audited at query-statement granularity.
- **Remediation:** Increase production `log_retention_days` to `365` (or export logs to immutable S3 Glacier archival in `Security` account), configure `aws_s3_bucket_logging` targeting a centralized access-logs bucket, and add `log_statement = "ddl"` / `pgaudit` parameters to `aws_rds_cluster_parameter_group.this`.
- **Verification Command:**
  ```bash
  checkov --config-file security/checkov/.checkov.yaml -d infrastructure --check CKV_AWS_338,CKV_AWS_18,CKV2_AWS_27
  ```

#### `TB6-D1` — Regional Database Saturation or S3/Aurora Replication Lag Breach
- **Category:** Denial of Service
- **Severity:** High
- **Current Posture:** `monitoring/main.tf` alerts on Aurora CPU `> 80%` and `DatabaseConnections`; `dr-failover.sh` verifies `AuroraGlobalDBReplicationLag` against `< 5 min` (`300000 ms`) SLO and `< 1 min` (`60000 ms`) drill target; `vpc/main.tf` provisions a single NAT Gateway per VPC (`aws_nat_gateway.this`).
- **Impact:** A single-AZ NAT Gateway failure disrupts private subnet egress to ECR/S3/STS in that region; high DB write spikes can increase cross-region replication lag beyond the RPO SLO.
- **Remediation:** Provision per-AZ NAT Gateways (or VPC Gateway/Interface Endpoints for S3, ECR, STS, Secrets Manager, CloudWatch Logs) for production high availability, and enforce connection pooling (`PgBouncer` / RDS Proxy) before Aurora.
- **Verification Command:**
  ```bash
  ./docs/dr-reports/dr-failover.sh --dry-run && grep -n "aws_nat_gateway" infrastructure/modules/vpc/main.tf
  ```

---

### TB-7: AWS Organizations Management / Security Account <-> Member Accounts

#### `TB7-E1` (`T-E1`) — Member Account Admin Disabling Guardrails or Abusing Break-Glass Role
- **Category:** Elevation of Privilege
- **Severity:** Critical
- **Current Posture:** `security/scp/deny-public-s3-and-unencrypted.json` explicitly denies `PutAccountPublicAccessBlock`, `PutBucketPublicAccessBlock`, and `DeletePublicAccessBlock` for all principals except `AtlasIDP-BreakGlassAdmin`, and `deny-unauthorized-regions.json` prevents regional sprawl across OUs.
- **Impact:** Without SCP enforcement on `Security`, `Shared Services`, and `Workloads` OUs—or if `AtlasIDP-BreakGlassAdmin` lacks hardware MFA + session alerts—a compromised workload admin could disable S3 Public Access Block, stop GuardDuty/Config, or escalate across accounts.
- **Remediation:** Attach both SCPs (`deny-unauthorized-regions.json`, `deny-public-s3-and-unencrypted.json`) plus an SCP denying `cloudtrail:StopLogging`, `guardduty:DeleteDetector`, `config:StopConfigurationRecorder`, and `securityhub:DisableSecurityHub` at the OU level; enforce hardware MFA and EventBridge -> PagerDuty alerting on every `AssumeRole` for `AtlasIDP-BreakGlassAdmin` and `OrganizationAccountAccessRole`.
- **Verification Command:**
  ```bash
  jq '.Statement[].Sid' security/scp/*.json && aws organizations list-policies --filter SERVICE_CONTROL_POLICY
  ```

#### `TB7-S1` — Unauthorized Execution of Chaos Experiments (`FIS`) or DR Failover (`dr-failover.sh`)
- **Category:** Spoofing
- **Severity:** High
- **Current Posture:** `docs/dr-reports/fis-experiments.json` references `AtlasIDP-FISExperimentRole` and `fis-eks-sa`, and `docs/dr-reports/dr-failover.sh` includes safety guards (`--dry-run`, refusing unplanned `--mode failover` when primary is Healthy unless `--force` is supplied).
- **Impact:** An unauthorized caller spoofing DR automation or invoking `aws fis start-experiment` / `aws rds failover-global-cluster` could terminate 50% of production EKS nodes or force an uncoordinated Aurora split/failover.
- **Remediation:** Restrict `fis:StartExperiment`, `rds:FailoverGlobalCluster`, `rds:RemoveFromGlobalCluster`, and `route53:ChangeResourceRecordSets` strictly to dedicated SRE break-glass/DR roles with MFA + change-ticket session tags, and keep FIS experiment templates scoped to non-prod (`Staging`) outside approved maintenance windows.
- **Verification Command:**
  ```bash
  jq '{roleArn, stopConditions, experimentOptions}' docs/dr-reports/fis-experiments.json && bash -n docs/dr-reports/dr-failover.sh
  ```

#### `TB7-T1` — Default VPC Security Group & Unpinned AZ Data Source Drift
- **Category:** Tampering
- **Severity:** Medium *(Partially Mitigated; `CKV_AWS_394` open)*
- **Current Posture:** `infrastructure/modules/vpc/main.tf` now defines `aws_default_security_group.this` with empty rules (`CKV2_AWS_12` passes) and sets `map_public_ip_on_launch = false` (`CKV_AWS_130` & Trivy `AWS-0164` pass). Live Checkov still flags `CKV_AWS_394` (`aws_availability_zones` not pinned to zone IDs, `3` failures).
- **Impact:** Without explicit AZ pinning, AWS expanding availability zones in `ap-south-1` or `ap-southeast-2` could cause Terraform subnet index drift during future applies.
- **Remediation:** Keep `aws_default_security_group.this` locked and `map_public_ip_on_launch = false`; pin explicit AZ lists via variables or `zone_id` filtering on `data.aws_availability_zones.available`.
- **Verification Command:**
  ```bash
  checkov --config-file security/checkov/.checkov.yaml -d infrastructure/modules/vpc --check CKV2_AWS_12,CKV_AWS_130,CKV_AWS_394
  ```

#### `TB7-R1` (`T-R1`) — Shadow Workload Creation in Unmonitored AWS Regions
- **Category:** Repudiation
- **Severity:** High
- **Current Posture:** `security/scp/deny-unauthorized-regions.json` restricts regional API actions to `ap-south-1`, `ap-southeast-2`, and `us-east-1`, exempting 17 global control-plane services (`iam:*`, `sts:*`, `organizations:*`, `route53:*`, `cloudfront:*`, `wafv2:*`, etc.) and admin/break-glass roles.
- **Impact:** Without the regional SCP attached and Organization-wide CloudTrail enabled, resources created in unmonitored regions (e.g., `eu-north-1`) could evade regional GuardDuty/Config checks and hide unauthorized compute/cryptomining activity.
- **Remediation:** Attach `deny-unauthorized-regions.json` to `Shared Services OU` and `Workloads OU`, enable Organization-wide multi-region CloudTrail (`is_multi_region_trail = true`, `is_organization_trail = true`), and deploy GuardDuty + Security Hub across all enabled regions from the `Security` account.
- **Verification Command:**
  ```bash
  jq '.Statement[0].Condition' security/scp/deny-unauthorized-regions.json && aws cloudtrail describe-trails --query 'trailList[*].{Name:Name,MultiRegion:IsMultiRegionTrail,Org:IsOrganizationTrail,LogValidation:LogFileValidationEnabled}'
  ```

#### `TB7-D1` — Unintended Multi-Region Split-Brain or Outage During DR Failover
- **Category:** Denial of Service
- **Severity:** High
- **Current Posture:** `docs/dr-reports/dr-failover.sh` checks primary health (`Route 53` + HTTP `/health` + EKS status) and Aurora replication lag before calling `failover-global-cluster`, falling back to `remove-from-global-cluster` only if the primary control plane is unreachable.
- **Impact:** Invoking `remove-from-global-cluster` while primary `ap-south-1` still accepts writes causes split-brain divergence between Mumbai and Sydney Aurora clusters, breaking RPO (`< 5 min`) and corrupting application state.
- **Remediation:** Enforce the `PRIMARY_HEALTH_STATUS` + `AuroraGlobalDBReplicationLag` preflight gates in `dr-failover.sh` (never pass `--force` without confirming Mumbai writer termination), and require dual SRE/Incident Commander authorization during SEV-1 regional failover (`docs/runbooks/region-failure.md`).
- **Verification Command:**
  ```bash
  ./docs/dr-reports/dr-failover.sh --mode failover --dry-run && ./docs/dr-reports/dr-failover.sh --mode switchover --dry-run
  ```
