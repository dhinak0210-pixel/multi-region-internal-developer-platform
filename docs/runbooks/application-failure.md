# Runbook: Application & ArgoCD GitOps Failure

## 1. Incident Description
This runbook covers failures in platform or tenant applications deployed on EKS, including:
- Pods stuck in `CrashLoopBackOff`, `ImagePullBackOff`, or `OOMKilled`.
- ArgoCD `Application` sync failures or `Degraded` health status.
- Elevated HTTP 5xx error rates or p99 latency spikes on Backstage IDP or tenant microservices.

## 2. Detection Method
- **Prometheus / Alertmanager**: `KubePodCrashLooping`, `KubePodOOMKilled`, `HighErrorRate5xx` (>1% for 5m), `HighLatencyP99` (>1.5s for 5m).
- **ArgoCD**: Application health status `Degraded` or sync status `OutOfSync` with sync errors.
- **Grafana**: Red/amber panels on the *Golden Signals* dashboard.

## 3. Severity
- **SEV-1 (Critical)**: Backstage IDP or core platform API is completely down for all users.
- **SEV-2 (High)**: Single tenant microservice degraded or ArgoCD unable to sync new deployments.

## 4. Investigation Commands
```bash
# Check pods in the affected namespace
kubectl get pods -n <namespace> -o wide

# Inspect pod events and termination reason (e.g., OOMKilled)
kubectl describe pod <pod-name> -n <namespace>

# View current and previous container logs
kubectl logs <pod-name> -n <namespace> --tail=200
kubectl logs <pod-name> -n <namespace> --previous --tail=200

# Check ArgoCD application status
argocd app get <app-name>
kubectl get applications -n argocd

# Check HPA / resource utilization
kubectl top pods -n <namespace>
kubectl get hpa -n <namespace>
```

## 5. Recovery Steps
1. **Bad Deployment / Regression**:
   - Roll back the Git commit in the GitOps repository and let ArgoCD auto-sync, OR perform an immediate ArgoCD rollback:
     ```bash
     argocd app history <app-name>
     argocd app rollback <app-name> <revision-id>
     ```
2. **OOMKilled / Resource Starvation**:
   - Temporarily patch memory limits or scale replicas if needed while preparing a GitOps PR:
     ```bash
     kubectl scale deployment/<name> -n <namespace> --replicas=<count>
     ```
3. **ImagePullBackOff**:
   - Verify ECR repository permissions, image tag existence, and IRSA / node IAM role `ecr:GetAuthorizationToken`.

## 6. Validation Procedure
- Confirm all pods in `<namespace>` are `Running` and `Ready` (`1/1` or `2/2`).
- Confirm ArgoCD reports `Synced` and `Healthy`.
- Verify 5xx error rate drops below `0.1%` and p99 latency returns to baseline on Grafana.

## 7. Escalation
- **Primary**: On-Call Platform SRE (for Backstage/ArgoCD/platform services) or Owning Service Team (for tenant microservices).
- **Secondary**: Platform Engineering Lead.

## 8. Post-Incident Review
- Document the faulty commit/image tag, why CI/CD gates did not catch it, and add automated smoke tests or resource limit alerts as needed.
