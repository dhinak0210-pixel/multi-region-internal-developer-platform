# AWS Fault Injection Service (FIS) Experiment Prerequisites

Before running any fault injection experiment in staging, confirm every prerequisite below. Do **not** execute FIS against `production`.

## 1. Account, Region & SCP Readiness

- Active AWS CLI identity must resolve to the designated **Staging** account (`aws sts get-caller-identity`).
- SCPs in `ap-south-1` and `ap-southeast-2` must permit `fis:*`, `ec2:*NetworkAcl*`, `eks:*`, and `rds:FailoverDBCluster`.
  > **Observed Current Blocker (`319698060219`)**: Parent Organization SCP `p-1gyd30e0` currently blocks `ap-south-1`. Primary-region (`ap-south-1`) staging experiments cannot run until the Management account (`896329383775`) permits `ap-south-1` or dedicated Staging account credentials are supplied.

## 2. Deployed Staging Infrastructure

Provision [`infrastructure/environments/staging/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/environments/staging/) (explicit owner approval required first):

- Mumbai (`ap-south-1`) primary VPC, EKS cluster (`>= 2` nodes for `terminate-nodegroup-instances` 50% test), Aurora Global DB primary cluster, and S3/ECR CRR.
- Sydney (`ap-southeast-2`) warm-standby VPC, EKS cluster, Aurora secondary cluster, and Route 53 failover health checks.
- FIS module (`infrastructure/modules/fis/`) enabled with `environment = "staging"`.

## 3. Kubernetes RBAC for `aws:eks:pod-delete`

`aws:eks:pod-delete` requires a ServiceAccount (`fis-eks-sa`) in the target namespace (`mlops-serving`) plus an EKS Access Entry (or `aws-auth` mapping) binding the FIS IAM Role (`module.fis.fis_role_arn`) to Kubernetes RBAC permissions (`pods: get, list, delete`):

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: fis-eks-sa
  namespace: mlops-serving
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: fis-pod-deleter
  namespace: mlops-serving
rules:
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["get", "list", "delete"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: fis-pod-deleter-binding
  namespace: mlops-serving
subjects:
  - kind: ServiceAccount
    name: fis-eks-sa
    namespace: mlops-serving
roleRef:
  kind: Role
  name: fis-pod-deleter
  apiGroup: rbac.authorization.k8s.io
```

## 4. Safety & Stop Conditions

- Every FIS template created by [`infrastructure/modules/fis/`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/infrastructure/modules/fis/) binds a CloudWatch stop-condition alarm (`*-fis-slo-stop-condition`, `5XXError > 25` in 1 minute).
- Verify CloudWatch alarm state is `OK` (not `INSUFFICIENT_DATA` blocking triggers unexpectedly) and Prometheus/Grafana dashboards are open prior to start.
- Confirm explicit written approval from the platform owner before triggering any experiment.
