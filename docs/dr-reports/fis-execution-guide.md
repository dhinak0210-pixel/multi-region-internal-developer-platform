# AWS FIS Staging Game Day Execution Guide

## 1. Pre-Execution Verification (Mandatory Gate)

```bash
# 1. Confirm staging account and non-production context
aws sts get-caller-identity
cd infrastructure/environments/staging
terraform output -json > /tmp/staging-outputs.json

# 2. Extract deployed FIS template IDs and stop-condition alarm ARN
jq '.fis_experiment_template_ids.value' /tmp/staging-outputs.json
STOP_ALARM=$(jq -r '.fis_stop_condition_alarm_arn.value' /tmp/staging-outputs.json)
aws cloudwatch describe-alarms --alarm-names "${STOP_ALARM##*:alarm:}" --region ap-south-1
```

Confirm owner approval before proceeding past this checkpoint.

## 2. Launching Controlled Experiments (One Scenario at a Time)

```bash
TEMPLATE_ID="<ID_FROM_TERRAFORM_OUTPUT>"
EXP_ID=$(aws fis start-experiment \
  --region ap-south-1 \
  --experiment-template-id "$TEMPLATE_ID" \
  --client-token "$(uuidgen)" \
  --query 'experiment.id' \
  --output text)
echo "Started experiment: $EXP_ID"
```

## 3. Live Monitoring & Emergency Abort

```bash
# Poll experiment state
aws fis get-experiment --region ap-south-1 --id "$EXP_ID" \
  --query 'experiment.{State:state,Actions:actions}'

# Emergency manual stop if unexpected impact occurs
aws fis stop-experiment --region ap-south-1 --id "$EXP_ID"
```

## 4. Scenario Sequence

1. **FIS-01 (`eks_workload_disruption`)**: Deletes 50% of `mlops-inference-api` pods; record pod recreate duration and HTTP 5xx count.
2. **FIS-02 (`eks_node_failure`)**: Terminates 50% of nodegroup instances; record ASG replacement time and readiness recovery.
3. **FIS-03 (`network_disruption`)**: Disrupts private subnet connectivity for `PT2M`; verify FIS restores original NACL cleanly on completion.
4. **FIS-04 (`aurora_failover`)**: Triggers `aws:rds:failover-db-cluster` in `ap-south-1`; measure writer cutover time and application connection recovery.
5. **FIS-05 (`regional_blackhole`)**: Disrupts `ap-south-1` public subnets for `PT3M`; observe Route 53 health check transition to `Unhealthy` and traffic routing to `ap-southeast-2`.

## 5. Post-Experiment Teardown

After recording observed metrics in [`game-day-results.md`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/docs/dr-reports/game-day-results.md), clean up temporary staging infrastructure using [`scripts/teardown.sh`](file:///home/dhina/Multi-Region%20Self-Service%20Internal%20Developer%20Platform%20on%20AWS/scripts/teardown.sh).
