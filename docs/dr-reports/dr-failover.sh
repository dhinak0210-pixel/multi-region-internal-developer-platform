#!/usr/bin/env bash
# ==============================================================================
# AtlasIDP Multi-Region Disaster Recovery Failover Automation Script
# ------------------------------------------------------------------------------
# Orchestrates failover from ap-south-1 (Mumbai Active) to ap-southeast-2
# (Sydney Warm Standby):
#   1. Verifies primary region health (Route 53 Health Check + ALB/EKS)
#   2. Checks Aurora Global Database replication lag (RPO validation)
#   3. Executes Aurora failover / switchover / read-replica promotion
#   4. Validates and optionally overrides Route 53 DNS failover routing
#   5. Verifies Sydney EKS nodes, Argo CD sync, and serving pods
#   6. Computes measured RTO (T_restored - T_failure) against platform SLOs
# ==============================================================================

set -euo pipefail

# ------------------------------------------------------------------------------
# Default Configuration (override via flags or environment variables)
# ------------------------------------------------------------------------------
DRY_RUN="${DRY_RUN:-false}"
FORCE="${FORCE:-false}"
FORCE_DNS_OVERRIDE="${FORCE_DNS_OVERRIDE:-false}"
MODE="${MODE:-failover}" # failover | switchover | promote-replica

PRIMARY_REGION="${PRIMARY_REGION:-ap-south-1}"
DR_REGION="${DR_REGION:-ap-southeast-2}"
ACCOUNT_ID="${ACCOUNT_ID:-}"

PRIMARY_EKS_CLUSTER="${PRIMARY_EKS_CLUSTER:-atlasidp-mumbai-eks}"
DR_EKS_CLUSTER="${DR_EKS_CLUSTER:-atlasidp-sydney-eks}"
NAMESPACE="${NAMESPACE:-mlops-production}"
APP_LABEL="${APP_LABEL:-app=mlops-inference-api}"
WORKLOAD_NAME="${WORKLOAD_NAME:-mlops-inference-api}"
TARGET_REPLICAS="${TARGET_REPLICAS:-4}"

GLOBAL_CLUSTER_ID="${GLOBAL_CLUSTER_ID:-atlasidp-global-db}"
DR_DB_CLUSTER_ID="${DR_DB_CLUSTER_ID:-atlasidp-aurora-sydney}"
DR_DB_CLUSTER_ARN="${DR_DB_CLUSTER_ARN:-}"
DR_REPLICA_ID="${DR_REPLICA_ID:-atlasidp-rds-sydney-replica}"
DYNAMODB_TABLE="${DYNAMODB_TABLE:-atlasidp-metadata}"

HOSTED_ZONE_ID="${HOSTED_ZONE_ID:-}"
HEALTH_CHECK_ID="${HEALTH_CHECK_ID:-}"
RECORD_NAME="${RECORD_NAME:-idp.atlasidp.internal}"
DR_ALB_DNS="${DR_ALB_DNS:-}"
DR_ALB_HOSTED_ZONE_ID="${DR_ALB_HOSTED_ZONE_ID:-Z1GM3OXH4ZPM65}"
PRIMARY_ENDPOINT="${PRIMARY_ENDPOINT:-https://idp.atlasidp.internal}"
DR_ENDPOINT="${DR_ENDPOINT:-https://sydney.idp.atlasidp.internal}"

RTO_SLO_SECONDS="${RTO_SLO_SECONDS:-1800}"         # Platform SLO: < 30 min
RTO_DRILL_SECONDS="${RTO_DRILL_SECONDS:-900}"      # Drill target: < 15 min
RPO_SLO_LAG_MS="${RPO_SLO_LAG_MS:-300000}"         # Platform SLO: < 5 min
RPO_DRILL_LAG_MS="${RPO_DRILL_LAG_MS:-60000}"      # Drill target: < 1 min
FAILURE_TIMESTAMP="${FAILURE_TIMESTAMP:-}"

# ------------------------------------------------------------------------------
# Logging & Helper Functions
# ------------------------------------------------------------------------------
log_info()  { printf '[%s] [INFO]  %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
log_warn()  { printf '[%s] [WARN]  %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }
log_error() { printf '[%s] [ERROR] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }
log_step()  { printf '\n[%s] === %s ===\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

usage() {
  cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Multi-region DR failover automation from ${PRIMARY_REGION} (Mumbai) to ${DR_REGION} (Sydney).

Options:
  --dry-run                   Simulate failover without modifying AWS or Kubernetes state
  --mode <mode>               DB promotion mode: failover (default) | switchover | promote-replica
  --primary-region <region>   Primary AWS region (default: ${PRIMARY_REGION})
  --dr-region <region>        DR AWS region (default: ${DR_REGION})
  --global-cluster <id>       Aurora Global Cluster ID (default: ${GLOBAL_CLUSTER_ID})
  --dr-cluster-arn <arn>      Target DR Aurora DB cluster ARN
  --dr-replica-id <id>        RDS read-replica identifier (for --mode promote-replica)
  --dr-eks-cluster <name>     DR EKS cluster name (default: ${DR_EKS_CLUSTER})
  --namespace <ns>            Kubernetes workload namespace (default: ${NAMESPACE})
  --hosted-zone-id <id>       Route 53 Hosted Zone ID
  --health-check-id <id>      Primary Route 53 Health Check ID
  --record-name <fqdn>        DNS record to validate/fail over (default: ${RECORD_NAME})
  --failure-timestamp <epoch> Optional UTC epoch seconds when outage was detected
  --force-dns-override        Explicitly push Route 53 DNS record change to DR ALB
  --force                     Proceed even if primary health checks still report Healthy
  -h, --help                  Show this help message and exit
EOF
}

run_cmd() {
  if [[ "${DRY_RUN}" == "true" ]]; then
    log_info "[DRY-RUN] Would execute: $*"
    return 0
  fi
  "$@"
}

require_cmd() {
  local cmd="$1"
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    log_error "Required command '${cmd}' not found in PATH."
    exit 1
  fi
}

format_duration() {
  local total_secs="$1"
  local mins=$((total_secs / 60))
  local secs=$((total_secs % 60))
  printf '%dm %02ds (%ds)' "${mins}" "${secs}" "${total_secs}"
}

# ------------------------------------------------------------------------------
# Argument Parsing
# ------------------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN="true"
      shift
      ;;
    --mode)
      MODE="${2:?Missing value for --mode}"
      shift 2
      ;;
    --primary-region)
      PRIMARY_REGION="${2:?Missing value for --primary-region}"
      shift 2
      ;;
    --dr-region)
      DR_REGION="${2:?Missing value for --dr-region}"
      shift 2
      ;;
    --global-cluster)
      GLOBAL_CLUSTER_ID="${2:?Missing value for --global-cluster}"
      shift 2
      ;;
    --dr-cluster-arn)
      DR_DB_CLUSTER_ARN="${2:?Missing value for --dr-cluster-arn}"
      shift 2
      ;;
    --dr-replica-id)
      DR_REPLICA_ID="${2:?Missing value for --dr-replica-id}"
      shift 2
      ;;
    --dr-eks-cluster)
      DR_EKS_CLUSTER="${2:?Missing value for --dr-eks-cluster}"
      shift 2
      ;;
    --namespace)
      NAMESPACE="${2:?Missing value for --namespace}"
      shift 2
      ;;
    --hosted-zone-id)
      HOSTED_ZONE_ID="${2:?Missing value for --hosted-zone-id}"
      shift 2
      ;;
    --health-check-id)
      HEALTH_CHECK_ID="${2:?Missing value for --health-check-id}"
      shift 2
      ;;
    --record-name)
      RECORD_NAME="${2:?Missing value for --record-name}"
      shift 2
      ;;
    --failure-timestamp)
      FAILURE_TIMESTAMP="${2:?Missing value for --failure-timestamp}"
      shift 2
      ;;
    --force-dns-override)
      FORCE_DNS_OVERRIDE="true"
      shift
      ;;
    --force)
      FORCE="true"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      log_error "Unknown option: $1"
      usage
      exit 1
      ;;
  esac
done

case "${MODE}" in
  failover|switchover|promote-replica) ;;
  *)
    log_error "Invalid --mode '${MODE}'. Expected: failover, switchover, or promote-replica."
    exit 1
    ;;
esac

# ------------------------------------------------------------------------------
# Step 0: Preflight & T_failure Baseline
# ------------------------------------------------------------------------------
log_step "Step 0: Preflight & Outage Timestamp Initialization"

if [[ "${DRY_RUN}" != "true" ]]; then
  require_cmd aws
  require_cmd jq
  require_cmd kubectl
  require_cmd curl
  require_cmd dig
  ACCOUNT_ID="$(aws sts get-caller-identity --query 'Account' --output text)"
  DR_DB_CLUSTER_ARN="${DR_DB_CLUSTER_ARN:-arn:aws:rds:${DR_REGION}:${ACCOUNT_ID}:cluster:${DR_DB_CLUSTER_ID}}"
  if [[ -z "${HOSTED_ZONE_ID}" || -z "${HEALTH_CHECK_ID}" || -z "${DR_ALB_DNS}" ]]; then
    log_error "Live failover requires HOSTED_ZONE_ID, HEALTH_CHECK_ID, and DR_ALB_DNS (pass via flags or env from Terraform outputs)."
    exit 1
  fi
  log_info "Authenticated AWS Account: ${ACCOUNT_ID}"
else
  for opt_cmd in aws jq; do
    if ! command -v "${opt_cmd}" >/dev/null 2>&1; then
      log_warn "[DRY-RUN] Optional CLI '${opt_cmd}' not found in PATH; continuing simulation."
    fi
  done
  ACCOUNT_ID="${ACCOUNT_ID:-dry-run-account}"
  DR_DB_CLUSTER_ARN="${DR_DB_CLUSTER_ARN:-arn:aws:rds:${DR_REGION}:${ACCOUNT_ID}:cluster:${DR_DB_CLUSTER_ID}}"
  HOSTED_ZONE_ID="${HOSTED_ZONE_ID:-DRY-RUN-ZONE}"
  HEALTH_CHECK_ID="${HEALTH_CHECK_ID:-DRY-RUN-HEALTH-CHECK}"
  DR_ALB_DNS="${DR_ALB_DNS:-dry-run-sydney-alb.ap-southeast-2.elb.amazonaws.com}"
  log_info "Running in --dry-run mode (no AWS or Kubernetes resources will be modified)."
fi

if [[ -n "${FAILURE_TIMESTAMP}" ]]; then
  T_FAILURE="${FAILURE_TIMESTAMP}"
else
  T_FAILURE="$(date -u +%s)"
fi
T_FAILURE_ISO="$(date -u -d "@${T_FAILURE}" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -r "${T_FAILURE}" +%Y-%m-%dT%H:%M:%SZ)"
log_info "Mode: ${MODE} | Primary: ${PRIMARY_REGION} | DR: ${DR_REGION}"
log_info "Outage detected timestamp (T_failure): ${T_FAILURE_ISO} (epoch=${T_FAILURE})"

# ------------------------------------------------------------------------------
# Step 1: Primary Region Health Check
# ------------------------------------------------------------------------------
log_step "Step 1: Verify Primary Region Health (${PRIMARY_REGION})"

PRIMARY_HEALTH_STATUS="UNKNOWN"
if [[ "${DRY_RUN}" == "true" ]]; then
  log_info "[DRY-RUN] Checking Route 53 health check: aws route53 get-health-check-status --health-check-id ${HEALTH_CHECK_ID}"
  log_info "[DRY-RUN] Checking primary endpoint: curl -fsS --max-time 5 ${PRIMARY_ENDPOINT}/health"
  log_info "[DRY-RUN] Checking primary EKS control plane: aws eks describe-cluster --name ${PRIMARY_EKS_CLUSTER} --region ${PRIMARY_REGION}"
  if [[ "${MODE}" == "switchover" ]]; then
    PRIMARY_HEALTH_STATUS="Healthy"
    log_info "[DRY-RUN] Planned switchover: Primary (${PRIMARY_REGION}) is Healthy; zero-data-loss switchover eligible."
  else
    PRIMARY_HEALTH_STATUS="Failure"
    log_warn "[DRY-RUN] Simulated primary health check state: Unhealthy (3 consecutive 30s ALB probe failures)."
  fi
else
  HC_FAILURES="$(aws route53 get-health-check-status \
    --health-check-id "${HEALTH_CHECK_ID}" \
    --query 'length(HealthCheckObservations[?StatusReport.Status!=`Success`])' \
    --output text 2>/dev/null || echo "error")"

  HTTP_CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "${PRIMARY_ENDPOINT}/health" || echo "000")"
  EKS_STATUS="$(aws eks describe-cluster \
    --name "${PRIMARY_EKS_CLUSTER}" \
    --region "${PRIMARY_REGION}" \
    --query 'cluster.status' \
    --output text 2>/dev/null || echo "UNREACHABLE")"

  log_info "Primary diagnostics -> Route53 failed checkers: ${HC_FAILURES}, HTTP /health: ${HTTP_CODE}, EKS status: ${EKS_STATUS}"

  if [[ "${HTTP_CODE}" == "200" && "${HC_FAILURES}" == "0" ]]; then
    PRIMARY_HEALTH_STATUS="Healthy"
    if [[ "${MODE}" == "failover" && "${FORCE}" != "true" ]]; then
      log_error "Primary region (${PRIMARY_REGION}) is Healthy. Use --mode switchover for planned rotation or --force to override."
      exit 1
    fi
  else
    PRIMARY_HEALTH_STATUS="Unhealthy"
    log_warn "Primary region (${PRIMARY_REGION}) confirmed degraded/unreachable. Proceeding with DR promotion."
  fi
fi

# ------------------------------------------------------------------------------
# Step 2: Aurora Global DB Replication Lag & RPO Verification
# ------------------------------------------------------------------------------
log_step "Step 2: Verify Aurora Global DB Replication Lag & DynamoDB Replica (${DR_REGION})"

MEASURED_LAG_MS="0"
if [[ "${DRY_RUN}" == "true" ]]; then
  log_info "[DRY-RUN] Querying global cluster topology: aws rds describe-global-clusters --global-cluster-identifier ${GLOBAL_CLUSTER_ID} --region ${DR_REGION}"
  log_info "[DRY-RUN] Querying CloudWatch metric AuroraGlobalDBReplicationLag for cluster ${DR_DB_CLUSTER_ID} in ${DR_REGION}"
  log_info "[DRY-RUN] Checking DynamoDB global table replica: aws dynamodb describe-table --table-name ${DYNAMODB_TABLE} --region ${DR_REGION}"
  MEASURED_LAG_MS="420"
  log_info "[DRY-RUN] Simulated AuroraGlobalDBReplicationLag: ${MEASURED_LAG_MS} ms (within < ${RPO_DRILL_LAG_MS} ms drill target & < ${RPO_SLO_LAG_MS} ms SLO)."
else
  aws rds describe-global-clusters \
    --global-cluster-identifier "${GLOBAL_CLUSTER_ID}" \
    --region "${DR_REGION}" \
    --query 'GlobalClusters[0].GlobalClusterMembers[*].{Arn:DBClusterArn,IsWriter:IsWriter}' \
    --output table

  END_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  START_TIME="$(date -u -d '10 minutes ago' +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -v-10M +%Y-%m-%dT%H:%M:%SZ)"

  MEASURED_LAG_MS="$(aws cloudwatch get-metric-statistics \
    --namespace AWS/RDS \
    --metric-name AuroraGlobalDBReplicationLag \
    --dimensions "Name=DBClusterIdentifier,Value=${DR_DB_CLUSTER_ID}" \
    --start-time "${START_TIME}" \
    --end-time "${END_TIME}" \
    --period 60 \
    --statistics Maximum \
    --region "${DR_REGION}" \
    --query 'sort_by(Datapoints, &Timestamp)[-1].Maximum' \
    --output text 2>/dev/null || echo "None")"

  if [[ "${MEASURED_LAG_MS}" == "None" || -z "${MEASURED_LAG_MS}" ]]; then
    log_warn "AuroraGlobalDBReplicationLag metric unavailable (possible primary outage); proceeding with DR promotion."
  else
    LAG_INT="${MEASURED_LAG_MS%.*}"
    log_info "Latest AuroraGlobalDBReplicationLag: ${MEASURED_LAG_MS} ms"
    if (( LAG_INT > RPO_SLO_LAG_MS )); then
      log_warn "Replication lag (${LAG_INT} ms) exceeds 5m RPO SLO (${RPO_SLO_LAG_MS} ms)!"
      if [[ "${FORCE}" != "true" ]]; then
        log_error "Aborting due to RPO lag breach. Re-run with --force to promote anyway."
        exit 1
      fi
    elif (( LAG_INT > RPO_DRILL_LAG_MS )); then
      log_warn "Replication lag (${LAG_INT} ms) exceeds 1m drill target (${RPO_DRILL_LAG_MS} ms) but meets 5m RPO SLO."
    else
      log_info "RPO check PASSED: replication lag ${LAG_INT} ms <= ${RPO_DRILL_LAG_MS} ms."
    fi
  fi

  DDB_STATUS="$(aws dynamodb describe-table \
    --table-name "${DYNAMODB_TABLE}" \
    --region "${DR_REGION}" \
    --query 'Table.TableStatus' \
    --output text 2>/dev/null || echo "NOT_FOUND")"
  log_info "DynamoDB global replica '${DYNAMODB_TABLE}' in ${DR_REGION}: ${DDB_STATUS}"
fi

# ------------------------------------------------------------------------------
# Step 3: Promote Secondary Database in Sydney (ap-southeast-2)
# ------------------------------------------------------------------------------
log_step "Step 3: Database Promotion (mode=${MODE}) in ${DR_REGION}"

case "${MODE}" in
  failover)
    log_info "Initiating unplanned Aurora Global Database failover to ${DR_DB_CLUSTER_ARN}..."
    if [[ "${DRY_RUN}" == "true" ]]; then
      run_cmd aws rds failover-global-cluster \
        --global-cluster-identifier "${GLOBAL_CLUSTER_ID}" \
        --target-db-cluster-identifier "${DR_DB_CLUSTER_ARN}" \
        --allow-data-loss \
        --region "${DR_REGION}"
      log_info "[DRY-RUN] Fallback if primary region control plane is unreachable:"
      log_info "[DRY-RUN]   aws rds remove-from-global-cluster --global-cluster-identifier ${GLOBAL_CLUSTER_ID} --db-cluster-identifier ${DR_DB_CLUSTER_ARN} --region ${DR_REGION}"
    else
      if ! aws rds failover-global-cluster \
        --global-cluster-identifier "${GLOBAL_CLUSTER_ID}" \
        --target-db-cluster-identifier "${DR_DB_CLUSTER_ARN}" \
        --allow-data-loss \
        --region "${DR_REGION}"; then
        log_warn "failover-global-cluster failed; attempting detach & standalone promotion via remove-from-global-cluster..."
        aws rds remove-from-global-cluster \
          --global-cluster-identifier "${GLOBAL_CLUSTER_ID}" \
          --db-cluster-identifier "${DR_DB_CLUSTER_ARN}" \
          --region "${DR_REGION}"
      fi
    fi
    ;;
  switchover)
    log_info "Initiating planned zero-data-loss Aurora Global Database switchover to ${DR_DB_CLUSTER_ARN}..."
    run_cmd aws rds switchover-global-cluster \
      --global-cluster-identifier "${GLOBAL_CLUSTER_ID}" \
      --target-db-cluster-identifier "${DR_DB_CLUSTER_ARN}" \
      --region "${DR_REGION}"
    ;;
  promote-replica)
    log_info "Promoting RDS read replica '${DR_REPLICA_ID}' to standalone writer in ${DR_REGION}..."
    run_cmd aws rds promote-read-replica \
      --db-instance-identifier "${DR_REPLICA_ID}" \
      --region "${DR_REGION}"
    ;;
esac

if [[ "${DRY_RUN}" == "true" ]]; then
  if [[ "${MODE}" == "promote-replica" ]]; then
    log_info "[DRY-RUN] Polling until RDS instance ${DR_REPLICA_ID} is available..."
  else
    log_info "[DRY-RUN] Polling until Aurora cluster ${DR_DB_CLUSTER_ID} is writer & available..."
  fi
  log_info "[DRY-RUN] Verification SQL: SELECT pg_is_in_recovery(); -> expected 'f' (read-write primary)"
else
  if [[ "${MODE}" == "promote-replica" ]]; then
    aws rds wait db-instance-available \
      --db-instance-identifier "${DR_REPLICA_ID}" \
      --region "${DR_REGION}"
    log_info "RDS standalone instance '${DR_REPLICA_ID}' is now available."
  else
    log_info "Waiting for Aurora cluster '${DR_DB_CLUSTER_ID}' to assume writer role..."
    for attempt in $(seq 1 30); do
      CLUSTER_STATUS="$(aws rds describe-db-clusters \
        --db-cluster-identifier "${DR_DB_CLUSTER_ID}" \
        --region "${DR_REGION}" \
        --query 'DBClusters[0].Status' \
        --output text)"
      WRITER_COUNT="$(aws rds describe-db-clusters \
        --db-cluster-identifier "${DR_DB_CLUSTER_ID}" \
        --region "${DR_REGION}" \
        --query 'length(DBClusters[0].DBClusterMembers[?IsClusterWriter==`true`])' \
        --output text)"
      if [[ "${CLUSTER_STATUS}" == "available" && "${WRITER_COUNT}" -ge 1 ]]; then
        log_info "Aurora cluster '${DR_DB_CLUSTER_ID}' is available with active writer (attempt ${attempt}/30)."
        break
      fi
      if [[ "${attempt}" -eq 30 ]]; then
        log_error "Timed out waiting for Aurora cluster '${DR_DB_CLUSTER_ID}' promotion."
        exit 1
      fi
      sleep 10
    done
  fi
fi

# ------------------------------------------------------------------------------
# Step 4: Route 53 DNS Failover Validation / Update
# ------------------------------------------------------------------------------
log_step "Step 4: Route 53 Failover Validation & DNS Verification"

if [[ "${FORCE_DNS_OVERRIDE}" == "true" ]]; then
  CHANGE_BATCH_FILE="$(mktemp)"
  trap 'rm -f "${CHANGE_BATCH_FILE}"' EXIT
  cat > "${CHANGE_BATCH_FILE}" <<EOF
{
  "Comment": "AtlasIDP DR failover override to ${DR_REGION} ALB",
  "Changes": [
    {
      "Action": "UPSERT",
      "ResourceRecordSet": {
        "Name": "${RECORD_NAME}.",
        "Type": "A",
        "AliasTarget": {
          "HostedZoneId": "${DR_ALB_HOSTED_ZONE_ID}",
          "DNSName": "${DR_ALB_DNS}",
          "EvaluateTargetHealth": true
        }
      }
    }
  ]
}
EOF
  if [[ "${DRY_RUN}" == "true" ]]; then
    log_info "[DRY-RUN] Would apply Route 53 change batch to hosted zone ${HOSTED_ZONE_ID}:"
    cat "${CHANGE_BATCH_FILE}"
  else
    CHANGE_ID="$(aws route53 change-resource-record-sets \
      --hosted-zone-id "${HOSTED_ZONE_ID}" \
      --change-batch "file://${CHANGE_BATCH_FILE}" \
      --query 'ChangeInfo.Id' \
      --output text)"
    log_info "Waiting for Route 53 DNS propagation (${CHANGE_ID})..."
    aws route53 wait resource-record-sets-changed --id "${CHANGE_ID}"
  fi
fi

if [[ "${DRY_RUN}" == "true" ]]; then
  log_info "[DRY-RUN] Checking Route 53 records: aws route53 list-resource-record-sets --hosted-zone-id ${HOSTED_ZONE_ID} --query \"ResourceRecordSets[?Name=='${RECORD_NAME}.']\""
  log_info "[DRY-RUN] Checking DNS resolution: dig +short ${RECORD_NAME}"
  log_info "[DRY-RUN] Simulated DNS resolution -> ${DR_ALB_DNS} (${DR_REGION})"
else
  aws route53 list-resource-record-sets \
    --hosted-zone-id "${HOSTED_ZONE_ID}" \
    --query "ResourceRecordSets[?Name=='${RECORD_NAME}.'].[Name,Type,Failover,HealthCheckId,AliasTarget.DNSName]" \
    --output table
  RESOLVED_IPS="$(dig +short "${RECORD_NAME}" || true)"
  log_info "DNS resolution for ${RECORD_NAME}: ${RESOLVED_IPS:-<empty>}"
fi

# ------------------------------------------------------------------------------
# Step 5: Verify & Scale Sydney EKS Workloads (ap-southeast-2)
# ------------------------------------------------------------------------------
log_step "Step 5: Verify & Scale Sydney EKS Cluster (${DR_EKS_CLUSTER})"

if [[ "${DRY_RUN}" == "true" ]]; then
  run_cmd aws eks update-kubeconfig --region "${DR_REGION}" --name "${DR_EKS_CLUSTER}"
  run_cmd kubectl get nodes -o wide
  run_cmd kubectl patch rollout "${WORKLOAD_NAME}" -n "${NAMESPACE}" --type merge -p "{\"spec\":{\"replicas\":${TARGET_REPLICAS}}}"
  run_cmd kubectl wait --for=condition=Ready pod -n "${NAMESPACE}" --all --timeout=300s
  run_cmd kubectl get pods -n "${NAMESPACE}" -l "${APP_LABEL}" -o wide
  run_cmd kubectl get applications -n argocd
  log_info "[DRY-RUN] Checking DR health endpoint: curl -fsS --max-time 5 ${DR_ENDPOINT}/health"
  log_info "[DRY-RUN] Simulated Sydney EKS status: 2/2 nodes Ready, ${TARGET_REPLICAS}/${TARGET_REPLICAS} pods Running, Argo CD Synced/Healthy, HTTP 200 OK."
else
  aws eks update-kubeconfig --region "${DR_REGION}" --name "${DR_EKS_CLUSTER}" >/dev/null
  kubectl get nodes -o wide

  # Ensure sufficient capacity on warm standby rollout or deployment
  if kubectl get rollout "${WORKLOAD_NAME}" -n "${NAMESPACE}" >/dev/null 2>&1; then
    kubectl patch rollout "${WORKLOAD_NAME}" -n "${NAMESPACE}" --type merge -p "{\"spec\":{\"replicas\":${TARGET_REPLICAS}}}"
  elif kubectl get deployment mlops-service -n "${NAMESPACE}" >/dev/null 2>&1; then
    kubectl scale deployment/mlops-service -n "${NAMESPACE}" --replicas="${TARGET_REPLICAS}"
  fi

  kubectl wait --for=condition=Ready pod -n "${NAMESPACE}" --all --timeout=300s
  kubectl get pods -n "${NAMESPACE}" -o wide
  kubectl get applications -n argocd 2>/dev/null || log_warn "Argo CD Application CRD not present in ${DR_EKS_CLUSTER}."

  DR_HTTP_CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "${DR_ENDPOINT}/health" || echo "000")"
  log_info "DR endpoint ${DR_ENDPOINT}/health returned HTTP ${DR_HTTP_CODE}"
  if [[ "${DR_HTTP_CODE}" != "200" ]]; then
    log_error "DR endpoint verification failed (HTTP ${DR_HTTP_CODE})."
    exit 1
  fi
fi

# ------------------------------------------------------------------------------
# Step 6: Compute Measured RTO (T_restored - T_failure) & Drill Summary
# ------------------------------------------------------------------------------
log_step "Step 6: Measured RTO & DR Summary Report"

T_RESTORED="$(date -u +%s)"
if [[ "${DRY_RUN}" == "true" ]]; then
  # In dry-run, show real elapsed wall-clock plus simulated cloud wait estimate (e.g., 285s = 4m45s)
  WALL_ELAPSED=$((T_RESTORED - T_FAILURE))
  SIMULATED_CLOUD_WAIT=285
  MEASURED_RTO=$((WALL_ELAPSED + SIMULATED_CLOUD_WAIT))
  RTO_LABEL="Simulated RTO"
else
  MEASURED_RTO=$((T_RESTORED - T_FAILURE))
  RTO_LABEL="Measured RTO "
fi

T_RESTORED_ISO="$(date -u -d "@${T_RESTORED}" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -r "${T_RESTORED}" +%Y-%m-%dT%H:%M:%SZ)"
RTO_FORMATTED="$(format_duration "${MEASURED_RTO}")"

RTO_SLO_STATUS="PASS (< 30m SLO)"
if (( MEASURED_RTO > RTO_SLO_SECONDS )); then
  RTO_SLO_STATUS="BREACH (> 30m SLO)"
elif (( MEASURED_RTO <= RTO_DRILL_SECONDS )); then
  RTO_SLO_STATUS="PASS (< 15m drill target & < 30m SLO)"
fi

cat <<EOF
--------------------------------------------------------------------------------
AtlasIDP Disaster Recovery Execution Summary
--------------------------------------------------------------------------------
  Dry Run              : ${DRY_RUN}
  Promotion Mode       : ${MODE}
  Primary Region       : ${PRIMARY_REGION} (Status: ${PRIMARY_HEALTH_STATUS})
  DR Region            : ${DR_REGION} (Cluster: ${DR_EKS_CLUSTER})
  Global DB / Cluster  : ${GLOBAL_CLUSTER_ID} -> ${DR_DB_CLUSTER_ID}
  T_failure (UTC)      : ${T_FAILURE_ISO}
  T_restored (UTC)     : ${T_RESTORED_ISO}
  RTO Formula          : T_restored - T_failure
  ${RTO_LABEL}        : ${RTO_FORMATTED}
  RTO SLO Evaluation   : ${RTO_SLO_STATUS}
  Measured DB Lag (RPO): ${MEASURED_LAG_MS} ms (Target: < 5m SLO / < 1m drill)
--------------------------------------------------------------------------------
EOF

if [[ "${DRY_RUN}" != "true" && "${MEASURED_RTO}" -gt "${RTO_SLO_SECONDS}" ]]; then
  exit 1
fi
