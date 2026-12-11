# ADR-001: Terraform over Crossplane for Core AWS Infrastructure

## Status
Accepted

## Context
AtlasIDP requires provisioning and managing foundational AWS infrastructure across multiple regions (`ap-south-1` and `ap-southeast-2`), including VPCs, EKS clusters, Aurora PostgreSQL Global Databases, S3/ECR CRR, Route 53, and IAM/IRSA roles. We evaluated two primary Infrastructure-as-Code (IaC) approaches:
1. **Terraform** (with S3/DynamoDB remote state and modular structure).
2. **Crossplane** (Kubernetes-native control plane managing AWS resources via CRDs).

## Decision
We chose **Terraform** for provisioning and managing all core AWS infrastructure, while using **ArgoCD + Helm/Kustomize** for Kubernetes-level workloads and platform add-ons.

## Consequences
### Positive
- **No Chicken-and-Egg Problem**: Terraform can bootstrap the EKS cluster itself without requiring an existing management Kubernetes cluster.
- **Mature AWS Provider & State Plan**: `terraform plan` provides an explicit, reviewable diff before applying destructive changes (especially critical for Aurora Global DB and VPCs).
- **Clear Separation of Concerns**: Infrastructure teams manage AWS primitives in Terraform; application/platform teams manage K8s manifests via ArgoCD.

### Negative
- **Drift Detection**: Unlike Crossplane's continuous reconciliation loop, Terraform requires scheduled CI drift-detection runs (`terraform plan -detailed-exitcode`).
- **Two Toolchains**: Engineers must understand both Terraform (for AWS) and Kubernetes/ArgoCD (for workloads).
