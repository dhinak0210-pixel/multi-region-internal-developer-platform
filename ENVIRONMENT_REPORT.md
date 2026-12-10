# ENVIRONMENT_REPORT.md — AtlasIDP Host & Toolchain Audit

**Audit Timestamp**: 2026-12-09T10:22:00+05:30  
**Workspace**: `/home/dhina/Multi-Region Self-Service Internal Developer Platform on AWS`

---

## 1. Host System & Hardware

| Component | Observed Value |
| :--- | :--- |
| **OS** | Ubuntu `26.04.1 LTS` (`resolute`) |
| **Kernel / Arch** | Linux `7.0.0-48-generic` (`x86_64`) |
| **CPU** | `12` logical cores |
| **Memory** | `12 GiB` total (`~3.7 GiB` available, `4.0 GiB` swap with `73 MiB` free) |
| **Disk (`/`)** | `468 GiB` total (`103 GiB` used, `342 GiB` available, `24%` used) |

> **Resource Sizing Constraint**: With `~3.7 GiB` available RAM, local Kubernetes (`kind`), PostgreSQL, Redis, Prometheus, Grafana, and Backstage must run with lean memory limits rather than full multi-node simulations simultaneously.

---

## 2. Installed CLI Tools & Runtimes

| Tool / Runtime | Status | Observed Version / Path |
| :--- | :--- | :--- |
| **Python** | Installed | `Python 3.14.4` (`/usr/bin/python3`) |
| **uv / uvx** | Installed | `uv 0.13.5` (`/home/dhina/.local/bin/uv`, `uvx`) |
| **pipx** | Installed | `1.8.0` |
| **Node.js / npm** | Installed | `Node v22.23.5` / `npm 10.9.9` (`/home/dhina/.local/bin/`) |
| **Docker** | Installed & Running | `29.1.3` (`/usr/bin/docker`, daemon accessible without `sudo`) |
| **Git** | Installed | `2.53.0` (`/home/dhina/.local/bin/git`) |
| **Terraform** | Installed | `v1.9.8` (`/home/dhina/.local/bin/terraform`) |
| **AWS CLI** | Installed | `aws-cli/2.43.3` (`/home/dhina/.local/bin/aws`) |
| **kubectl / Kustomize** | Installed | Client `v1.37.3`, Kustomize `v5.8.1` (`/home/dhina/.local/bin/kubectl`) |
| **Helm** | Installed | `v3.16.4+g7877b45` (`/home/dhina/.local/bin/helm`) |
| **eksctl** | Installed | `0.233.0` (`/home/dhina/.local/bin/eksctl`) |
| **Kind** | Installed & Running | `kind v0.25.0` (`/home/dhina/.local/bin/kind`, cluster `atlasidp-local` active) |
| **gh (GitHub CLI)** | Installed | `gh version 2.106.1` (`/home/dhina/.local/bin/gh`) |
| **Checkov** | Installed | `3.4.14` (via `uv tool` in `/home/dhina/.local/bin/checkov`) |
| **Trivy** | Installed | `Version: 0.77.0` (`/home/dhina/.local/bin/trivy`) |
| **Ruff** | Installed | `ruff 0.17.6` (`/home/dhina/.local/bin/ruff`) |
| **jq** | Installed | `/usr/bin/jq` |

---

## 3. Optional / Containerized Dependencies

| Dependency | Status / Resolution | License / Cost |
| :--- | :--- | :--- |
| **PostgreSQL 16 & Redis 7** | Running in `docker-compose.yml` (`atlasidp-postgres` on `127.0.0.1:5433`, `atlasidp-redis` on `127.0.0.1:6379`) | PostgreSQL / BSD (Free) |
| **Prometheus & Grafana** | Running in `docker-compose.yml` (`atlasidp-prometheus` on `:9090`, `atlasidp-grafana` on `:3000`) | Apache-2.0 / AGPL-3.0 (Free) |
| **`minikube`** | Not needed — `kind v0.25.0` is running `atlasidp-local` with Kyverno `v1.20.0` & Argo Rollouts | Apache-2.0 (Free) |
| **`go`, `rustc`, `java`** | Not needed — platform stack is Python + Node.js/TypeScript + Terraform | Open Source (Free) |

---

## 4. Repository & Local Cluster State

- **Git Repository**: Publicly published on `main` at https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform (`origin` configured); `gh auth` authenticated as `dhinak0210-pixel` (system `keyring`), live CI + Code Scanning verified green (`48569936237`, `48569945008`), and local Kind/Compose containers torn down cleanly after E2E demo verification (`$0.00` AWS spend).
- **Kind Cluster**: `atlasidp-local` (`kindest/node:v1.31.2`) verified live (`kyverno-admission-controller` `v1.20.0` `5/5` `ValidatingPolicy` `READY`, `argo-rollouts`, and `2/2` `mlops-service` pods) and torn down cleanly to free host RAM (reproducible via [README.md](README.md)).
- **Local Services**: `docker-compose.yml` (`postgres`, `redis`, `prometheus`, `grafana`, `mlops-service`) & Developer Portal ([server.py](platform/backstage/portal/server.py) on `:7007`) verified live end-to-end and stopped cleanly to reclaim host memory.
- **AWS CLI Authentication**: **Not authenticated** (`default` has no credentials; `next-big-thing` login session expired — requires `aws login`).

---

## 5. Antigravity Capabilities (Skills, Plugins, MCP Servers & IDE Extensions)

### Installed Plugins (Relevant to AtlasIDP)
- `cloud-platform-engineering` (**Enabled**, `15` skills: `aws-architecture`, `terraform-modules`, `aws-well-architected`, `eks-kubernetes`, `docker-containers`, `backstage-idp`, `gitops-argocd`, `argo-rollouts`, `devsecops-hardening`, `kyverno-policies`, `prometheus-monitoring`, `grafana-dashboards`, `sre-slo-management`, `finops-aws`, `disaster-recovery`)
- `google-developer-knowledge` (**Enabled**, `1` skill + Developer Knowledge MCP)
- `context7` (**Installed**, `disabled: false`, `1` skill + Context7 MCP)
- `firebase` (**Enabled**, `13` skills + `firebase-mcp-server`)
- Standalone skills in `~/.agents/skills/`: `aws-containers`, `aws-database`, `aws-iam`, `aws-networking`, `aws-observability`, `aws-security`, `aws-storage`, `aws-well-architected-review`, `aws-billing-and-cost-management`, `github-actions-templates`, `playwright-cli`

### MCP Servers Connectivity Status
| Server | Connection Status | Live Verification Evidence |
| :--- | :--- | :--- |
| **`aws-knowledge`** | **Connected & Working** | `aws___list_regions` returned `37` AWS regions |
| **`terraform`** | **Connected & Working** | `get_latest_provider_version(hashicorp/aws)` returned `6.75.0` |
| **`github-mcp-server`** | **Connected & Working** | `get_me` authenticated as `dhinak0210-pixel` |
| **`docker`** | **Connected & Working** | `docker_system_version` returned Engine `29.1.3` |
| **`playwright`** | **Connected & Working** | `browser_tabs(list)` succeeded |
| **`firebase-mcp-server`** | **Connected & Working** | `developerknowledge_search_documents` returned official docs |
| **`aws-eks`** | **Connected (Awaiting AWS Auth)** | Responded live; `list_api_versions` needs valid AWS credentials (`aws login`) |
| **`context7_context7`** | **Needs UI Toggle / Reload** | Endpoint `https://mcp.context7.com/mcp` returned `200 OK` via direct HTTP, but session loader reports tool disabled; toggle in Customizations UI |
| **`grafana-cloud-mcp`** | **Not Installed (Optional)** | Available in Marketplace only for hosted Grafana Cloud; local stack uses OSS Grafana |

### Installed IDE Extensions (`~/.antigravity-ide/extensions/`)
Verified installed:
- Python (`ms-python.python`, `ms-python.debugpy`, `ms-python.vscode-python-envs`)
- Ruff (`charliermarsh.ruff`)
- Terraform (`hashicorp.terraform`)
- Docker / Containers (`ms-azuretools.vscode-docker`, `ms-azuretools.vscode-containers`)
- Kubernetes (`ms-kubernetes-tools.vscode-kubernetes-tools`)
- YAML (`redhat.vscode-yaml`)
- GitLens (`eamodio.gitlens`)
- GitHub Actions (`github.vscode-github-actions`)

### Tool Permissions Summary
- Local shell execution, file read/write/edit, Docker daemon, local Kind cluster, and verified MCP servers (`github-mcp-server`, `docker`, `playwright`, `aws-knowledge`, `terraform`, `firebase-mcp-server`) are permitted and operational.
- AWS cloud provisioning and destructive host/infra operations remain gated behind explicit user approval and AWS CLI login.
