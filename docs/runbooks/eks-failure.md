# Runbook: EKS Control Plane & Node Group Failure

## 1. Incident Description
This runbook covers failures in the Amazon EKS cluster, including:
- EKS Control Plane API unavailability or elevated latency (`apiserver` 5xx errors).
- Managed Node Group (`system` or `workload`) nodes entering `NotReady` state or failing to join.
- Karpenter / Cluster Autoscaler failing to provision capacity during traffic spikes.
- CoreDNS or AWS Load Balancer Controller / VPC CNI (`aws-node`) daemonset failures.

## 2. Detection Method
- **Prometheus / Alertmanager**: `KubeAPIDown`, `KubeNodeNotReady`, `KubeNodeUnreachable`, `KubeDeploymentReplicasMismatch` (on `coredns` or `aws-load-balancer-controller`).
- **CloudWatch / EventBridge**: EKS Control Plane health events or EC2 Auto Scaling Group instance termination spikes.
- **Synthetic Checks**: External health check on Backstage IDP or sample microservice returning `502`/`503`/`504`.

## 3. Severity
- **SEV-1 (Critical)**: Control plane completely unreachable in primary region (`ap-south-1`) or >50% of worker nodes `NotReady` causing production outage.
- **SEV-2 (High)**: Single AZ node group failure or autoscaler stuck, degraded capacity without full outage.

## 4. Investigation Commands
```bash
# Set context to the affected cluster
aws eks update-kubeconfig --region ap-south-1 --name atlasidp-mumbai-eks

# Check node status and conditions
kubectl get nodes -o wide
kubectl describe nodes | grep -A 5 "Conditions:"

# Check critical kube-system pods (VPC CNI, CoreDNS, kube-proxy)
kubectl get pods -n kube-system -o wide
kubectl logs -n kube-system -l k8s-app=aws-node --tail=100
kubectl logs -n kube-system -l k8s-app=kube-dns --tail=100

# Check recent cluster events
kubectl get events -A --sort-by='.lastTimestamp' | tail -n 30

# Check AWS EC2 / ASG status for managed node groups
aws eks describe-nodegroup --cluster-name atlasidp-mumbai-eks --nodegroup-name workload-ng --region ap-south-1
```

## 5. Recovery Steps
1. **Node `NotReady` / Exhausted**:
   - Cordon and drain affected nodes if pods are stuck:
     ```bash
     kubectl cordon <node-name>
     kubectl drain <node-name> --ignore-daemonsets --delete-emptydir-data --force
     ```
   - Terminate the unhealthy EC2 instance so the Managed Node Group / ASG replaces it:
     ```bash
     aws ec2 terminate-instances --instance-ids <instance-id> --region ap-south-1
     ```
2. **VPC CNI / CoreDNS Failure**:
   - Restart the affected DaemonSet/Deployment:
     ```bash
     kubectl rollout restart daemonset/aws-node -n kube-system
     kubectl rollout restart deployment/coredns -n kube-system
     ```
3. **EKS Control Plane Unreachable**:
   - Verify AWS Health Dashboard for EKS service events in `ap-south-1`.
   - If the control plane is unresponsive for >10 minutes, initiate **Regional Failover** to `ap-southeast-2` using [region-failure.md](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/docs/runbooks/region-failure.md).

## 6. Validation Procedure
- Confirm all nodes report `Ready`: `kubectl get nodes`
- Confirm `kube-system` pods are `Running` with `0` recent restarts.
- Verify ArgoCD sync status is `Healthy` and `Synced` across all platform applications.
- Confirm Backstage IDP and workload `/health` endpoints return `200 OK`.

## 7. Escalation
- **Primary**: On-Call Platform SRE (PagerDuty: `atlas-sre-primary`)
- **Secondary**: Cloud Infrastructure Lead
- **External**: AWS Enterprise Support (open a SEV-1 case if EKS Control Plane is degraded).

## 8. Post-Incident Review
- Complete a blameless post-mortem within 48 hours of resolution.
- Record timeline, root cause, EKS/K8s event logs, and action items (e.g., PDB adjustments, node group sizing, or CNI IPAMD tuning).
