# AtlasIDP Production Readiness — Security Audit & Verification Report

- **Audit Date**: 2026-12-11
- **Scope**: OIDC Authentication, RBAC, Cookie/CSRF Safety, Secret Hygiene, CORS, Container Hardening, Kyverno Policy Enforcement, and Trivy Static/Image Scans

## 1. Security Control Verification Matrix

| Attack / Risk Vector | Control Implemented | Automated / Live Evidence | Result |
| :--- | :--- | :--- | :---: |
| Missing authentication (`POST /predict`, `/api/scaffold`, `/api/scaffold/download/*`) | Fail-closed default (`401 Unauthorized` + `WWW-Authenticate: Bearer`) | Tested in `tests/test_oidc_security.py` + live Keycloak E2E | **PASS** |
| Demo-open accidental exposure in production | `oidc_auth.is_production_mode()` detects `ENVIRONMENT`, `ATLASIDP_ENVIRONMENT`, `ATLASIDP_ENV`, `PORTAL_ENV`, `VERCEL_ENV`, `NODE_ENV=production` or `ATLASIDP_PRODUCTION=true` and unconditionally blocks `demo-open` | Tested in `test_production_mode_unconditionally_disables_demo_open`; repo config check verifies zero files enable demo-open | **PASS** |
| Invalid / tampered JWT | RS256/ES256/PS256 signature verification via JWKS (`kid`) | Tampered signatures and `Basic` auth schemes return `401` | **PASS** |
| `alg=none` & `HS256` algorithm confusion | `oidc_auth.ALLOWED_JWT_ALGORITHMS` allowlist rejects `none` and `HS*` before signature check | Raw forged `HS256` token signed with public RSA PEM rejected `401` (`UNSUPPORTED_ALG`) | **PASS** |
| Expired / future / wrong-issuer / wrong-audience JWT | `PyJWT` strict validation of `exp`, `nbf`, `iss`, `aud` | Returns `401` with `TOKEN_EXPIRED`, `INVALID_ISSUER`, `INVALID_AUDIENCE` | **PASS** |
| Forged or expired session cookies | HMAC-SHA256 cookie sealing (`OIDC_COOKIE_SECRET`); every cookie-backed request re-runs full JWT expiry + claim verification | Tampered HMAC signature -> `401`; validly sealed cookie wrapping expired JWT -> `401` (`TOKEN_EXPIRED`) | **PASS** |
| Cookie CSRF mutation bypass | `SameSite=Lax`, `HttpOnly`, conditional `Secure`, plus `Origin` vs `Host` validation on cookie-authenticated mutations | Cross-origin `Origin: https://evil-attacker.example` `POST /predict` rejected `403` (`CSRF_ORIGIN_MISMATCH`) | **PASS** |
| Role escalation / authorization bypass | RBAC checks across `viewer`, `developer`, `mlops-operator`, `platform-admin` | `viewer` denied `403` on `/predict` & `/api/scaffold`; `developer` denied `403` on `production` scaffolding; `platform-admin` permitted | **PASS** |
| Path traversal & unauth ZIP enumeration | Auth enforced before filename regex `[a-z0-9-]+` | Unauthenticated traversal returns `404`/`401`; invalid service names rejected `400` | **PASS** |
| Secret exposure & credential leaks | Env-only secret injection (`OIDC_CLIENT_SECRET`, `OIDC_COOKIE_SECRET`, `ARGOCD_TOKEN`, `K8S_BEARER_TOKEN`, `PROMETHEUS_TOKEN`); URL userinfo + bearer scrubbers | Error bodies, `/auth/me`, `/healthcheck`, and `/api/catalog` contain zero secret substrings; `.gitignore` ignores `.env` & `.env.*` | **PASS** |
| Insecure CORS | Explicit origin allowlist in `main.py`; `allow_credentials=False`; zero wildcard `*` | Untrusted `Origin` omitted from `Access-Control-Allow-Origin`; `access-control-allow-credentials != true` | **PASS** |
| Container security | `applications/mlops-service/Dockerfile` builds `appuser` non-root, removes `pip`/`ensurepip`; Helm & Rollout enforce `runAsNonRoot`, `readOnlyRootFilesystem`, `allowPrivilegeEscalation: false`, `capabilities.drop: [ALL]`, `RuntimeDefault` seccomp | Verified in `tests/test_oidc_security.py` and live Kind Pod specs | **PASS** |
| Kubernetes policy violations | 5 Kyverno `ValidatingPolicy` CEL rules + Kubernetes `PodSecurity=restricted` | Denied `non-compliant-test-pod.yaml`, denied unapproved `nginx:latest` via `restrict-image-registry-and-tag`, denied incomplete `ResourceQuota` via `require-namespace-quota` in live Kind | **PASS** |

## 2. Trivy Vulnerability, Misconfiguration & Secret Scan Results

1. **Repository Secret Scan**:
   - Command: `trivy fs --scanners secret --exit-code 1 --skip-dirs .venv,.git,.terraform,generated-services .`
   - Result: **0 secrets found** (exit code `0`).
2. **Repository Misconfiguration Scan (`CRITICAL`, `HIGH`)**:
   - Command: `trivy fs --scanners secret,misconfig --severity CRITICAL,HIGH --skip-dirs .venv,.git,.terraform,generated-services,platform/templates .`
   - Result: **51 config files scanned**. **0 findings** across Dockerfile, Helm chart, all 16 Terraform modules / 5 environment stacks, all GitOps manifests, Observability manifests, and all 5 Kyverno policies.
   - Only expected finding: **3 HIGH** misconfigurations inside [`security/kyverno/examples/non-compliant-test-pod.yaml`](../../security/kyverno/examples/non-compliant-test-pod.yaml) (`KSV-0014`, `KSV-0017`, `KSV-0118`), which is intentionally insecure to verify Kyverno & PSA admission denial.
   - Note: `platform/templates/mlops-service/skeleton/` is excluded from pre-render HCL/Helm parsing because it contains unrendered Jinja2 (`${{ values.* }}`, `{% if ... %}`) expressions until scaffolded.
3. **Container Image CVE Scan (`mlops-service:0.1.0`)**:
   - Command (`CI gate`): `trivy image --skip-db-update --severity CRITICAL,HIGH --ignore-unfixed mlops-service:0.1.0`
   - Result: **0 fixable CRITICAL/HIGH vulnerabilities** (`0` in Debian 13.8 OS packages, `0` across Python packages, `0` secrets).
   - Unfixed upstream advisories (`without --ignore-unfixed`): `47 HIGH`, `0 CRITICAL` in upstream Debian 13.8 base packages (no vendor fix released yet at scan time).

## 3. Remaining Security / Production Gaps (Out of Zero-Cost Scope)

1. **AWS Cloud Governance Not Executed Live**: AWS Organizations OUs, SCP enforcement (note existing parent Org SCP `p-1gyd30e0` blocks `ap-south-1` on account `319698060219`), GuardDuty, Security Hub, and CloudTrail remain Terraform-verified and AWS-unapplied at `$0` budget.
2. **Keycloak TLS & External Domain**: Local Docker Compose Keycloak runs HTTP dev transport (`sslRequired: none`, loopback-bound `127.0.0.1:8080`). Production deployments must enforce HTTPS (`sslRequired: external`), non-dev database storage (PostgreSQL), and secret injection via AWS Secrets Manager / ESO.
3. **Argo CD `argocd-initial-admin-secret`**: The local Kind verification script reads Argo CD's initial secret to query `/api/v1/applications`; production Argo CD must disable the built-in admin account and integrate SSO/RBAC.
4. **Live Public Portfolio URLs (Vercel / AWS Lambda)**: Because demo-open mode is disabled by default and production configurations do not permit `demo-open`, calling `/predict` or `/api/scaffold` anonymously on hosted previews requires either a configured OIDC provider (`OIDC_ISSUER_URL`) or configured `ATLASIDP_RBAC_TOKENS_JSON`.
