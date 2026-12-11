# AtlasIDP OIDC Authentication & RBAC Setup Guide

AtlasIDP uses OpenID Connect (OIDC) with Keycloak, PKCE (`S256`), asymmetric JWT verification (`RS256`/`ES256`/`PS256`), and fail-closed Role-Based Access Control (RBAC) across the developer portal UI and FastAPI endpoints (`main.py`, `platform/backstage/portal/server.py`, `platform/backstage/portal/oidc_auth.py`).

## 1. Security Model & Fail-Closed Guarantees

| Control | Behavior |
| :--- | :--- |
| Default posture | Fail-closed (`401 Unauthorized` when missing or invalid credentials) |
| Production safety | `demo-open` mode is **unconditionally forbidden** whenever `ENVIRONMENT`, `ATLASIDP_ENVIRONMENT`, `PORTAL_ENV`, `VERCEL_ENV`, `NODE_ENV` = `production`/`prod` or `ATLASIDP_PRODUCTION=true` (even if `ATLASIDP_ALLOW_DEMO_MODE=true` is set) |
| Protected endpoints | `POST /api/scaffold`, `GET /api/scaffold/download/{service_name}.zip`, `POST /predict` |
| Signing algorithms | Asymmetric only (`RS256`, `RS384`, `RS512`, `ES256`, `ES384`, `PS256`, `PS384`); `alg=none` and symmetric `HS*` algorithm-confusion tokens are rejected with `401` (`UNSUPPORTED_ALG`) |
| Claims validated | Cryptographic signature via JWKS (`kid`), `exp`, `nbf`, `iat`, `iss`, `aud` |
| Browser flow | Authorization Code + PKCE (`S256`), `state`, `nonce`, and HMAC-SHA256-signed `HttpOnly`, `SameSite=Lax` cookies (`atlasidp_session`, `atlasidp_oidc_tx`) |
| CSRF protection | Cross-origin mutating requests authenticated via cookie are rejected with `403` (`CSRF_ORIGIN_MISMATCH`) |

## 2. RBAC Role Matrix

Roles are extracted from `roles`, `realm_access.roles`, and `resource_access.<OIDC_CLIENT_ID>.roles`:

| Role | `GET /api/catalog` | `POST /predict` | `POST /api/scaffold` (`dev`/`staging`) | `POST /api/scaffold` (`production`) | `GET /api/scaffold/download/*.zip` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Anonymous / unauthenticated | Metadata only (catalog status) | `401` | `401` | `401` | `401` |
| `viewer` | `200` | `403` | `403` | `403` | `403` |
| `developer` | `200` | `200` | `200` | `403` | `200` |
| `mlops-operator` | `200` | `200` | `403` | `403` | `403` |
| `platform-admin` | `200` | `200` | `200` | `200` | `200` |

Override required roles via environment variables if needed:
- `ATLASIDP_SCAFFOLD_ROLES` (default: `developer,platform-admin`)
- `ATLASIDP_PROD_SCAFFOLD_ROLES` (default: `platform-admin`)
- `ATLASIDP_PREDICT_ROLES` (default: `developer,platform-admin,mlops-operator`)

## 3. Environment Variables Reference

Configure secrets via environment variables or `.env` (never commit secrets; see [`.env.example`](../../.env.example)):

- `OIDC_ISSUER_URL`: External browser-facing issuer URL (for example, `http://127.0.0.1:8080/realms/atlasidp`).
- `OIDC_INTERNAL_URL`: Optional internal URL inside Docker Compose or Kubernetes (for example, `http://keycloak:8080/realms/atlasidp`) used for server-to-server JWKS fetches and code exchanges.
- `OIDC_CLIENT_ID`: OIDC client identifier (`atlasidp-portal`).
- `OIDC_AUDIENCE`: Comma-separated allowed `aud` values (defaults to `OIDC_CLIENT_ID`).
- `OIDC_CLIENT_SECRET`: Confidential client secret when not using a public PKCE client (leave empty for public PKCE clients).
- `OIDC_JWKS_URL`: Optional override for JWKS discovery (`{issuer}/protocol/openid-connect/certs`).
- `OIDC_COOKIE_SECRET`: 32+ byte random secret (`openssl rand -hex 32`) used to HMAC-sign session cookies.
- `ATLASIDP_ALLOW_DEMO_MODE`: Set to `false` (default). Only honored in non-production environments when no OIDC/RBAC configuration exists.

## 4. Configuring a Keycloak OIDC Client

1. **Create Realm & Roles**:
   Create realm `atlasidp` with realm roles `platform-admin`, `developer`, `mlops-operator`, and `viewer` (provided pre-configured in [atlasidp-realm.json](../../platform/backstage/keycloak/atlasidp-realm.json)).
2. **Configure Client (`atlasidp-portal`)**:
   - **Client Authentication**: `Off` (public PKCE client with `pkce.code.challenge.method=S256`) or `On` behind TLS with `OIDC_CLIENT_SECRET` passed via environment variable.
   - **Valid Redirect URIs**: `https://<portal-host>/auth/callback` (local dev: `http://127.0.0.1:7007/auth/callback`).
   - **Valid Post Logout Redirect URIs**: `https://<portal-host>/*`.
   - **Audience Mapper**: Add an `oidc-audience-mapper` protocol mapper targeting `atlasidp-portal` with `access.token.claim=true` and `id.token.claim=true` so access tokens contain explicit `aud` validation claims.
   - **Role Mapper**: Add an `oidc-usermodel-realm-role-mapper` putting realm roles into `roles` and `realm_access.roles`.
   - **Production TLS**: Set `sslRequired: "external"` in production realms (never `none`).

## 5. Local Zero-Cost Keycloak Testing (Docker Compose)

1. Export strong ephemeral credentials (not stored on disk):

```bash
export KC_BOOTSTRAP_ADMIN_USERNAME=admin
export KC_BOOTSTRAP_ADMIN_PASSWORD="$(openssl rand -hex 16)"
export ATLASIDP_OIDC_DEV_PASSWORD="$(openssl rand -hex 16)"
export ATLASIDP_OIDC_ADMIN_PASSWORD="$(openssl rand -hex 16)"
export ATLASIDP_OIDC_VIEWER_PASSWORD="$(openssl rand -hex 16)"
export OIDC_COOKIE_SECRET="$(openssl rand -hex 32)"
```

2. Start Keycloak and bootstrap the RBAC users (`alice-dev`, `bob-admin`, `viewer-ro`):

```bash
docker compose --profile oidc up -d keycloak --wait
./platform/backstage/keycloak/bootstrap-users.sh
```

3. Run the AtlasIDP Portal connected to local Keycloak:

```bash
OIDC_ISSUER_URL=http://127.0.0.1:8080/realms/atlasidp \
OIDC_CLIENT_ID=atlasidp-portal \
OIDC_AUDIENCE=atlasidp-portal \
.venv/bin/uvicorn main:app --host 127.0.0.1 --port 7007
```

4. Visit `http://127.0.0.1:7007/` and click **Sign in with Keycloak (OIDC)**, or verify endpoints with `/auth/me` and `/auth/logout`.

5. Tear down when finished:

```bash
docker compose --profile oidc down --remove-orphans
```
