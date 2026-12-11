# Runbook: Security Incident & Credential Compromise

## 1. Incident Description
This runbook covers security incidents within AtlasIDP, including:
- Compromised IAM credentials, IRSA roles, or AWS Secrets Manager secrets.
- Unauthorized access to EKS API server or container escape / crypto-mining pods.
- Critical CVE discovered in a running container image or dependency.

## 2. Detection Method
- **AWS GuardDuty**: High/Critical findings (e.g., `UnauthorizedAccess:IAMUser/MaliciousIPCaller`, `Execution:Kubernetes/ExecInPod`).
- **CloudTrail / EKS Audit Logs**: Unusual API calls (`AssumeRole`, `GetSecretValue`, `CreateAccessKey`) from unknown IPs.
- **Trivy / Kyverno**: Policy violation or critical vulnerability alert in ECR / EKS.

## 3. Severity
- **SEV-1 (Critical)**: Active exploitation, confirmed credential leak, or unauthorized data access.
- **SEV-2 (High)**: Critical CVE in production image without confirmed exploitation.

## 4. Investigation Commands
```bash
# Check GuardDuty findings
aws guardduty list-findings --detector-id <detector-id> --region ap-south-1

# Query CloudTrail for suspicious IAM/STS activity
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=AssumeRole --max-results 20

# Inspect suspicious pods in EKS
kubectl get pods -A -o wide | grep -E "unknown|suspicious"
kubectl logs <pod-name> -n <namespace> --all-containers
```

## 5. Recovery Steps
1. **Contain Compromised IAM Role / User**:
   - Attach `AWSDenyAll` policy or revoke active sessions immediately:
     ```bash
     aws iam put-role-policy --role-name <role-name> --policy-name EmergencyDenyAll --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Deny","Action":"*","Resource":"*"}]}'
     ```
2. **Isolate Compromised Pod**:
   - Apply a deny-all `NetworkPolicy` to the pod/namespace before terminating (to preserve forensic state if needed), then delete the pod.
3. **Rotate Secrets**:
   - Rotate affected secrets in AWS Secrets Manager and trigger External Secrets Operator (`kubectl annotate externalsecret <name> force-sync=$(date +%s)`).

## 6. Validation Procedure
- Confirm no unauthorized sessions or pods remain active.
- Verify rotated secrets are synced and applications are healthy.
- Confirm GuardDuty findings are archived/resolved.

## 7. Escalation
- **Primary**: On-Call Platform SRE + Security Operations (SecOps)
- **Executive**: CISO / Legal (if customer or PII data exposure is suspected).

## 8. Post-Incident Review
- Conduct a joint SRE + SecOps post-mortem.
- Tighten IAM least-privilege boundaries, Kyverno admission policies, and ECR image scanning gates.
