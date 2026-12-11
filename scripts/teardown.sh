#!/usr/bin/env bash
# ==============================================================================
# AtlasIDP Safe Non-Production Infrastructure Teardown Script
# ------------------------------------------------------------------------------
# Safely plans and (only upon explicit reviewed confirmation) destroys an isolated
# ephemeral environment (dev or staging) while strictly protecting:
#   - Production, Shared Services, Management, and Security accounts/states
#   - Remote Terraform state S3 buckets & DynamoDB lock tables
#   - Centralized CloudTrail / audit logging resources
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENVIRONMENT=""
TF_DIR=""
EXECUTE="false"
CONFIRM_PHRASE=""
PROTECTED_ACCOUNT_IDS="${PROTECTED_ACCOUNT_IDS:-896329383775}"
REPORT_DIR="${REPORT_DIR:-/tmp/atlasidp-teardown}"
TIMESTAMP_UTC="$(date -u +%Y%m%dT%H%M%SZ)"

log_info()  { printf '[%s] [INFO]  %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }
log_warn()  { printf '[%s] [WARN]  %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }
log_error() { printf '[%s] [ERROR] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }

usage() {
  cat <<EOF
Usage: $(basename "$0") --environment <dev|staging> [OPTIONS]

Safely generates and reviews a Terraform destroy plan for an isolated non-production
environment. By default runs in --plan-only review mode and never executes destroy
unless --execute and the exact confirmation phrase are supplied.

Options:
  -e, --environment <env>       Target environment (allowed: dev, staging; forbidden: production, shared, management, security)
  -d, --tf-dir <path>           Override Terraform directory (default: infrastructure/environments/<env>)
      --plan-only               Generate reviewed destroy plan and redacted report without destroying (default)
      --execute                 Execute the reviewed destroy plan after validating confirmation phrase
      --confirm-phrase <text>   Explicit phrase matching "DESTROY <env> <12-digit-account-id>"
      --report-dir <dir>        Directory for teardown logs & redacted report (default: ${REPORT_DIR})
  -h, --help                    Show this help message and exit

Exit codes:
  0  Success (plan reviewed or destroy completed cleanly)
  1  Missing prerequisite, usage error, or unauthenticated AWS CLI
  2  Forbidden environment or protected AWS account (production/shared/management/security)
  3  Confirmation phrase missing or mismatched
  4  Protected shared/audit resource detected inside destroy plan
EOF
}

validate_environment() {
  local env_name="$1"
  case "${env_name}" in
    dev|staging)
      return 0
      ;;
    production|prod|shared|shared-services|management|security|mumbai|sydney)
      log_error "Refusing teardown: environment '${env_name}' is protected (only isolated 'dev' or 'staging' allowed)."
      exit 2
      ;;
    "")
      log_error "Missing --environment flag. Specify 'dev' or 'staging'."
      usage >&2
      exit 1
      ;;
    *)
      log_error "Unknown or unsupported environment '${env_name}'. Allowed: dev, staging."
      exit 2
      ;;
  esac
}

check_protected_account() {
  local acct="$1"
  IFS=',' read -r -a protected <<< "${PROTECTED_ACCOUNT_IDS}"
  for p in "${protected[@]}"; do
    p_trimmed="${p// /}"
    if [[ -n "${p_trimmed}" && "${acct}" == "${p_trimmed}" ]]; then
      log_error "Refusing teardown: active AWS account (****${acct: -4}) is listed in PROTECTED_ACCOUNT_IDS (Management/Security/Shared)."
      exit 2
    fi
  done
}

redact_stream() {
  local acct="$1"
  sed -E \
    -e "s/${acct}/****${acct: -4}/g" \
    -e 's/(AKIA|ASIA)[A-Z0-9]{16}/[REDACTED_ACCESS_KEY]/g' \
    -e 's/(ghp_|gho_|github_pat_)[A-Za-z0-9_]+/[REDACTED_TOKEN]/g' \
    -e 's/("?(password|secret|token)"?\s*[:=]\s*)"[^"]+"/\1"[REDACTED]"/g'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -e|--environment)
      ENVIRONMENT="${2:?Missing value for --environment}"
      shift 2
      ;;
    -d|--tf-dir)
      TF_DIR="${2:?Missing value for --tf-dir}"
      shift 2
      ;;
    --plan-only)
      EXECUTE="false"
      shift
      ;;
    --execute)
      EXECUTE="true"
      shift
      ;;
    --confirm-phrase)
      CONFIRM_PHRASE="${2:?Missing value for --confirm-phrase}"
      shift 2
      ;;
    --report-dir)
      REPORT_DIR="${2:?Missing value for --report-dir}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      log_error "Unknown argument: $1"
      usage >&2
      exit 1
      ;;
  esac
done

validate_environment "${ENVIRONMENT}"

if [[ -z "${TF_DIR}" ]]; then
  TF_DIR="${REPO_ROOT}/infrastructure/environments/${ENVIRONMENT}"
fi

if [[ ! -d "${TF_DIR}" ]]; then
  log_error "Terraform directory not found: ${TF_DIR}"
  exit 1
fi

for cmd in aws terraform grep; do
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    log_error "Required tool '${cmd}' is not installed."
    exit 1
  fi
done

# 1. Verify isolated backend configuration
if [[ -f "${TF_DIR}/backend.tf" ]]; then
  if ! grep -Eq "key\s*=\s*\"${ENVIRONMENT}/terraform\.tfstate\"" "${TF_DIR}/backend.tf"; then
    log_error "Safety abort: ${TF_DIR}/backend.tf does not isolate state key to '${ENVIRONMENT}/terraform.tfstate'."
    exit 4
  fi
fi

# 2. Verify active AWS STS identity & ensure non-protected account
CALLER_JSON="$(aws sts get-caller-identity --output json 2>/dev/null)" || {
  log_error "AWS STS identity check failed. Run 'aws login' before invoking teardown."
  exit 1
}
ACCOUNT_ID="$(printf '%s' "${CALLER_JSON}" | python3 -c "import json,sys; print(json.load(sys.stdin)['Account'])")"
check_protected_account "${ACCOUNT_ID}"

mkdir -p "${REPORT_DIR}"
PLAN_FILE="${REPORT_DIR}/${ENVIRONMENT}-destroy-${TIMESTAMP_UTC}.tfplan"
RAW_LOG="${REPORT_DIR}/teardown-${ENVIRONMENT}-${TIMESTAMP_UTC}.raw.log"
REPORT_FILE="${REPORT_DIR}/teardown-${ENVIRONMENT}-${TIMESTAMP_UTC}-redacted.md"

log_info "Authenticated AWS account: ****${ACCOUNT_ID: -4} | Environment: ${ENVIRONMENT}"
log_info "Target Terraform directory: ${TF_DIR}"
log_info "Execution mode: $([[ "${EXECUTE}" == "true" ]] && echo "EXECUTE_AFTER_CONFIRMATION" || echo "PLAN_REVIEW_ONLY")"

# 3. Generate destroy plan (never auto-destroy prior to review)
log_info "Initializing Terraform backend (reconfigure skipped; reading configured state)..."
terraform -chdir="${TF_DIR}" init -input=false >>"${RAW_LOG}" 2>&1

log_info "Generating reviewed Terraform destroy plan: ${PLAN_FILE}"
terraform -chdir="${TF_DIR}" plan -destroy -input=false -out="${PLAN_FILE}" >>"${RAW_LOG}" 2>&1

PLAN_TEXT="$(terraform -chdir="${TF_DIR}" show -no-color "${PLAN_FILE}")"
DESTROY_TARGETS="$(printf '%s\n' "${PLAN_TEXT}" | grep -E '^\s*# .+ will be destroyed' || true)"

# 4. Scan destroy plan for protected shared/audit resources
if printf '%s\n' "${DESTROY_TARGETS}" | grep -Eq 'aws_organizations|aws_cloudtrail|central_logging|central-logs|terraform-state|terraform-locks'; then
  log_error "Safety abort: destroy plan references protected Organizations, CloudTrail, or state backend resources!"
  rm -f "${PLAN_FILE}"
  exit 4
fi

printf '\n=== Resources Targeted for Destruction ===\n%s\n===========================================\n' "${DESTROY_TARGETS:-<none>}"

EXPECTED_PHRASE="DESTROY ${ENVIRONMENT} ${ACCOUNT_ID}"

if [[ "${EXECUTE}" == "true" ]]; then
  if [[ -z "${CONFIRM_PHRASE}" && -t 0 ]]; then
    printf '\nType exact confirmation phrase (%s): ' "DESTROY ${ENVIRONMENT} ****${ACCOUNT_ID: -4} [use full 12-digit ID]"
    read -r CONFIRM_PHRASE
  fi
  if [[ "${CONFIRM_PHRASE}" != "${EXPECTED_PHRASE}" ]]; then
    log_error "Confirmation phrase did not match expected format 'DESTROY ${ENVIRONMENT} <ACCOUNT_ID>'. Aborting without destroying resources."
    exit 3
  fi

  log_info "Applying reviewed destroy plan..."
  terraform -chdir="${TF_DIR}" apply -input=false "${PLAN_FILE}" 2>&1 | tee -a "${RAW_LOG}" >/dev/null
  APPLY_STATUS="DESTROYED_AFTER_CONFIRMATION"
else
  APPLY_STATUS="PLAN_REVIEW_ONLY_NO_RESOURCES_DELETED"
fi

# 5. Write redacted report preserving audit hygiene
REDACTED_LOG_TAIL="$(tail -n 40 "${RAW_LOG}" | redact_stream "${ACCOUNT_ID}")"
{
  echo "# AtlasIDP Redacted Teardown Report (${ENVIRONMENT})"
  echo ""
  echo "- **Timestamp (UTC)**: \`${TIMESTAMP_UTC}\`"
  echo "- **Environment**: \`${ENVIRONMENT}\`"
  echo "- **AWS Account (Masked)**: \`****${ACCOUNT_ID: -4}\`"
  echo "- **Status**: \`${APPLY_STATUS}\`"
  echo "- **Audit Trail / Central Logging Preserved**: Verified (protected resource scan passed)"
  echo ""
  echo "## Targeted Destroy Plan Summary"
  echo '```text'
  printf '%s\n' "${DESTROY_TARGETS:-No resources targeted}" | redact_stream "${ACCOUNT_ID}"
  echo '```'
  echo ""
  echo "## Redacted Execution Log Tail"
  echo '```text'
  printf '%s\n' "${REDACTED_LOG_TAIL}"
  echo '```'
} > "${REPORT_FILE}"

rm -f "${RAW_LOG}"
log_info "Redacted teardown report saved: ${REPORT_FILE}"
