"""Keycloak OIDC authentication, JWT verification, and RBAC enforcement for AtlasIDP.

Security design principles:
- Fail closed by default and NEVER allow demo-open mode in production.
- Asymmetric JWT verification only (`RS256`, `RS384`, `RS512`, `ES256`, `ES384`, `PS256`).
- Strictly validates cryptographic signature (via JWKS), `exp`, `nbf`, `iss`, and `aud`.
- Supports Authorization Code + PKCE (S256) login/callback/logout with HMAC-signed HttpOnly cookies.
- Extracts RBAC roles from `roles`, `realm_access.roles`, and `resource_access.<client>.roles`.
- Zero hardcoded credentials or secret leakage in error responses.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import jwt
from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

ALLOWED_JWT_ALGORITHMS = ("RS256", "RS384", "RS512", "ES256", "ES384", "PS256", "PS384")
SESSION_COOKIE_NAME = "atlasidp_session"
OIDC_TX_COOKIE_NAME = "atlasidp_oidc_tx"
PRODUCTION_ENV_VALUES = {"production", "prod"}
TRUTHY_VALUES = {"true", "1", "yes", "on"}
FALSY_VALUES = {"false", "0", "no", "off"}

_EPHEMERAL_COOKIE_KEY = secrets.token_bytes(32)
_JWKS_LOCK = threading.Lock()
_JWKS_CACHE: dict[str, dict[str, Any]] = {}
_DISCOVERY_LOCK = threading.Lock()
_DISCOVERY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def parse_bool_env(raw: str | None, *, default: bool = False) -> bool:
    """Parse boolean environment string cleanly."""
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in TRUTHY_VALUES:
        return True
    if normalized in FALSY_VALUES:
        return False
    return default


def is_production_mode() -> bool:
    """Return True whenever any deployment environment indicator denotes production.

    In production mode, demo-open authentication is unconditionally forbidden.
    """
    for var in (
        "ENVIRONMENT",
        "ATLASIDP_ENVIRONMENT",
        "ATLASIDP_ENV",
        "PORTAL_ENV",
        "VERCEL_ENV",
        "NODE_ENV",
    ):
        val = os.getenv(var, "").strip().lower()
        if val in PRODUCTION_ENV_VALUES:
            return True
    for bool_var in ("ATLASIDP_PRODUCTION", "PRODUCTION_MODE"):
        if parse_bool_env(os.getenv(bool_var), default=False):
            return True
    return False


def _load_rbac_tokens() -> dict[str, dict[str, Any]]:
    """Load optional static Bearer/API-key principals and roles from env vars."""
    tokens: dict[str, dict[str, Any]] = {}
    single_token = os.getenv("ATLASIDP_API_TOKEN", "").strip()
    if single_token:
        roles = {r.strip() for r in os.getenv("ATLASIDP_API_ROLES", "developer,platform-admin").split(",") if r.strip()}
        tokens[single_token] = {"subject": "api-token-user", "roles": roles or {"developer"}}

    raw_json = os.getenv("ATLASIDP_RBAC_TOKENS_JSON", "").strip()
    if raw_json:
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                for tok, meta in parsed.items():
                    if isinstance(meta, dict) and str(tok).strip():
                        roles = {str(r).strip() for r in meta.get("roles", ["developer"]) if str(r).strip()}
                        tokens[str(tok)] = {
                            "subject": str(meta.get("subject", "token-user")),
                            "roles": roles or {"developer"},
                        }
        except json.JSONDecodeError:
            pass
    return tokens


def _oidc_issuers() -> list[str]:
    raw = os.getenv("OIDC_ISSUER_URL", "").strip()
    if not raw:
        return []
    return [part.strip().rstrip("/") for part in raw.split(",") if part.strip()]


def _primary_oidc_issuer() -> str:
    issuers = _oidc_issuers()
    return issuers[0] if issuers else ""


def _internal_oidc_base() -> str:
    internal = os.getenv("OIDC_INTERNAL_URL", "").strip().rstrip("/")
    return internal or _primary_oidc_issuer()


def _oidc_client_id() -> str:
    return os.getenv("OIDC_CLIENT_ID", "atlasidp-portal").strip() or "atlasidp-portal"


def _oidc_expected_audiences() -> list[str]:
    raw = os.getenv("OIDC_AUDIENCE", "").strip()
    if raw:
        return [part.strip() for part in raw.split(",") if part.strip()]
    return [_oidc_client_id()]


def is_oidc_configured() -> bool:
    """Return True if an OIDC issuer or JWKS endpoint/static public key is configured."""
    return bool(
        _oidc_issuers()
        or os.getenv("OIDC_JWKS_URL", "").strip()
        or os.getenv("OIDC_STATIC_PUBLIC_KEY_PEM", "").strip()
    )


def is_demo_open_allowed() -> bool:
    """Allow demo-open ONLY outside production, ONLY with explicit opt-in, and ONLY when no auth is configured."""
    if is_production_mode():
        return False
    if os.getenv("ATLASIDP_AUTH_MODE", "").strip().lower() == "enforced":
        return False
    if is_oidc_configured() or _load_rbac_tokens():
        return False
    allow_demo = parse_bool_env(os.getenv("ATLASIDP_ALLOW_DEMO_MODE"), default=False)
    explicit_demo = os.getenv("ATLASIDP_AUTH_MODE", "").strip().lower() == "demo-open"
    return allow_demo or explicit_demo


def auth_mode_status() -> dict[str, Any]:
    """Return non-sensitive authentication configuration telemetry for healthcheck/UI."""
    prod = is_production_mode()
    oidc = is_oidc_configured()
    rbac = bool(_load_rbac_tokens())
    demo = is_demo_open_allowed()

    if oidc:
        mode = "oidc-enforced"
    elif rbac:
        mode = "token-enforced"
    elif demo:
        mode = "demo-open"
    else:
        mode = "enforced-unconfigured" if prod else "enforced"

    return {
        "mode": mode,
        "production_mode": prod,
        "oidc_configured": oidc,
        "rbac_tokens_configured": rbac,
        "demo_open_allowed": demo,
        "oidc_issuer": _primary_oidc_issuer() or None,
        "oidc_client_id": _oidc_client_id() if oidc else None,
    }


def _http_timeout() -> float:
    try:
        return max(0.5, float(os.getenv("OIDC_HTTP_TIMEOUT_SECONDS", "5.0")))
    except ValueError:
        return 5.0


def _build_ssl_context() -> ssl.SSLContext:
    ca_cert = os.getenv("OIDC_CA_CERT", "").strip()
    if ca_cert and Path(ca_cert).is_file():
        return ssl.create_default_context(cafile=ca_cert)
    ctx = ssl.create_default_context()
    if parse_bool_env(os.getenv("OIDC_INSECURE_SKIP_TLS"), default=False) and not is_production_mode():
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _validate_http_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid OIDC URL scheme")
    return url


def _is_internal_host(host: str | None) -> bool:
    if not host:
        return False
    lowered = host.lower().strip("[]")
    return (
        lowered in {"127.0.0.1", "localhost", "::1"}
        or "." not in lowered
        or lowered.endswith((".local", ".internal", ".svc", ".cluster.local"))
        or lowered.startswith(("10.", "192.168.", "172.16.", "172.17.", "172.18."))
    )


def _http_json(
    url: str,
    *,
    method: str = "GET",
    form_data: dict[str, str] | None = None,
) -> dict[str, Any]:
    _validate_http_url(url)
    parsed = urllib.parse.urlsplit(url)
    headers = {"Accept": "application/json"}
    body: bytes | None = None
    if form_data is not None:
        body = urllib.parse.urlencode(form_data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    handlers: list[Any] = []
    if _is_internal_host(parsed.hostname):
        handlers.append(urllib.request.ProxyHandler({}))
    if parsed.scheme == "https":
        handlers.append(urllib.request.HTTPSHandler(context=_build_ssl_context()))
    opener = urllib.request.build_opener(*handlers)
    with opener.open(req, timeout=_http_timeout()) as resp:
        raw = resp.read().decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError("Expected JSON object from OIDC provider")
        return data


def _get_oidc_discovery() -> dict[str, Any]:
    base = _internal_oidc_base()
    if not base:
        return {}
    now = time.monotonic()
    with _DISCOVERY_LOCK:
        cached = _DISCOVERY_CACHE.get(base)
        if cached and cached[0] > now:
            return cached[1]
    discovery_url = f"{base}/.well-known/openid-configuration"
    try:
        doc = _http_json(discovery_url)
    except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
        doc = {}
    if doc:
        with _DISCOVERY_LOCK:
            _DISCOVERY_CACHE[base] = (time.monotonic() + 300.0, doc)
    return doc


def _jwks_url() -> str:
    explicit = os.getenv("OIDC_JWKS_URL", "").strip()
    if explicit:
        return explicit
    discovery = _get_oidc_discovery()
    if isinstance(discovery.get("jwks_uri"), str) and discovery["jwks_uri"].strip():
        return discovery["jwks_uri"].strip()
    base = _internal_oidc_base()
    if base:
        return f"{base}/protocol/openid-connect/certs"
    return ""


def _fetch_jwks(jwks_uri: str, *, force_refresh: bool = False) -> dict[str, Any]:
    ttl = 300.0
    now = time.monotonic()
    with _JWKS_LOCK:
        entry = _JWKS_CACHE.get(jwks_uri)
        if entry and not force_refresh and entry["expires_at"] > now:
            return entry["payload"]
        if entry and force_refresh and (now - entry["fetched_at"]) < 5.0:
            # Rate-guard repeated JWKS refreshes triggered by unknown kid probes
            return entry["payload"]

    payload = _http_json(jwks_uri)
    if "keys" not in payload or not isinstance(payload["keys"], list):
        raise ValueError("JWKS response missing 'keys' list")
    with _JWKS_LOCK:
        _JWKS_CACHE[jwks_uri] = {
            "payload": payload,
            "fetched_at": time.monotonic(),
            "expires_at": time.monotonic() + ttl,
        }
    return payload


def _clear_oidc_caches() -> None:
    """Clear cached OIDC discovery and JWKS entries (primarily for tests)."""
    with _JWKS_LOCK:
        _JWKS_CACHE.clear()
    with _DISCOVERY_LOCK:
        _DISCOVERY_CACHE.clear()


def _resolve_signing_key(token: str) -> Any:
    static_pem = os.getenv("OIDC_STATIC_PUBLIC_KEY_PEM", "").strip()
    if static_pem:
        return static_pem

    jwks_uri = _jwks_url()
    if not jwks_uri:
        raise HTTPException(
            status_code=503,
            detail="OIDC JWKS endpoint is not configured.",
            headers={"X-Auth-Error": "OIDC_JWKS_UNCONFIGURED"},
        )

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Malformed JWT header.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "MALFORMED_JWT"},
        ) from exc

    alg = str(header.get("alg", "")).strip()
    if alg not in ALLOWED_JWT_ALGORITHMS:
        raise HTTPException(
            status_code=401,
            detail="Unsupported or insecure JWT signing algorithm.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "UNSUPPORTED_ALG"},
        )

    kid = header.get("kid")
    try:
        jwks = _fetch_jwks(jwks_uri, force_refresh=False)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Unable to reach OIDC JWKS endpoint for token verification.",
            headers={"X-Auth-Error": "JWKS_UNREACHABLE"},
        ) from exc

    def _find_jwk(jwk_set: dict[str, Any]) -> dict[str, Any] | None:
        keys = [k for k in jwk_set.get("keys", []) if isinstance(k, dict)]
        if kid:
            for item in keys:
                if item.get("kid") == kid:
                    return item
            return None
        signing_keys = [k for k in keys if k.get("use", "sig") == "sig"]
        if len(signing_keys) == 1:
            return signing_keys[0]
        if len(keys) == 1:
            return keys[0]
        return None

    matched = _find_jwk(jwks)
    if matched is None:
        try:
            jwks = _fetch_jwks(jwks_uri, force_refresh=True)
            matched = _find_jwk(jwks)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Failed refreshing OIDC JWKS keys.",
                headers={"X-Auth-Error": "JWKS_UNREACHABLE"},
            ) from exc

    if matched is None:
        raise HTTPException(
            status_code=401,
            detail="JWT signing key identifier (kid) not found in trusted JWKS.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "UNKNOWN_KID"},
        )

    try:
        return jwt.PyJWK.from_dict(matched).key
    except Exception as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid JWK key material.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_JWK"},
        ) from exc


def _extract_roles_from_claims(claims: dict[str, Any]) -> set[str]:
    roles: set[str] = set()
    top_roles = claims.get("roles")
    if isinstance(top_roles, list):
        roles.update(str(r).strip() for r in top_roles if str(r).strip())

    realm_access = claims.get("realm_access")
    if isinstance(realm_access, dict) and isinstance(realm_access.get("roles"), list):
        roles.update(str(r).strip() for r in realm_access["roles"] if str(r).strip())

    client_id = _oidc_client_id()
    resource_access = claims.get("resource_access")
    if isinstance(resource_access, dict):
        client_entry = resource_access.get(client_id)
        if isinstance(client_entry, dict) and isinstance(client_entry.get("roles"), list):
            roles.update(str(r).strip() for r in client_entry["roles"] if str(r).strip())
    return roles


def verify_jwt_token(token: str, *, expected_nonce: str | None = None) -> dict[str, Any]:
    """Verify an OIDC JWT (signature, alg, exp, nbf, iss, aud) and return principal metadata."""
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid JWT format.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_JWT"},
        ) from exc

    alg = str(header.get("alg", "")).strip()
    if alg not in ALLOWED_JWT_ALGORITHMS:
        raise HTTPException(
            status_code=401,
            detail="Rejected JWT: disallowed or missing asymmetric signing algorithm.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "UNSUPPORTED_ALG"},
        )

    signing_key = _resolve_signing_key(token)
    allowed_issuers = _oidc_issuers()
    expected_audiences = _oidc_expected_audiences()

    decode_kwargs: dict[str, Any] = {
        "algorithms": list(ALLOWED_JWT_ALGORITHMS),
        "leeway": 5,
        "options": {
            "verify_signature": True,
            "verify_exp": True,
            "verify_nbf": True,
            "verify_iat": True,
            "verify_iss": bool(allowed_issuers),
            "verify_aud": bool(expected_audiences),
            "require": ["exp", "iss", "sub"],
        },
    }
    if expected_audiences:
        decode_kwargs["audience"] = expected_audiences
    if len(allowed_issuers) == 1:
        decode_kwargs["issuer"] = allowed_issuers[0]

    try:
        claims = jwt.decode(token, signing_key, **decode_kwargs)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=401,
            detail="Access token has expired.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "TOKEN_EXPIRED"},
        ) from exc
    except jwt.InvalidIssuerError as exc:
        raise HTTPException(
            status_code=401,
            detail="Token issuer validation failed.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_ISSUER"},
        ) from exc
    except jwt.InvalidAudienceError as exc:
        raise HTTPException(
            status_code=401,
            detail="Token audience validation failed.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_AUDIENCE"},
        ) from exc
    except jwt.ImmatureSignatureError as exc:
        raise HTTPException(
            status_code=401,
            detail="Token is not yet valid.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "TOKEN_NOT_YET_VALID"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="JWT verification failed.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_TOKEN"},
        ) from exc

    if len(allowed_issuers) > 1:
        token_iss = str(claims.get("iss", "")).rstrip("/")
        if token_iss not in allowed_issuers:
            raise HTTPException(
                status_code=401,
                detail="Token issuer validation failed.",
                headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_ISSUER"},
            )

    if expected_nonce is not None and claims.get("nonce") != expected_nonce:
        raise HTTPException(
            status_code=401,
            detail="OIDC nonce validation failed.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_NONCE"},
        )

    roles = _extract_roles_from_claims(claims)
    subject = str(claims.get("preferred_username") or claims.get("email") or claims.get("sub") or "oidc-user")
    return {
        "authenticated": True,
        "auth_type": "oidc-jwt",
        "subject": subject,
        "sub": str(claims.get("sub", "")),
        "email": claims.get("email"),
        "preferred_username": claims.get("preferred_username"),
        "roles": roles,
        "issuer": claims.get("iss"),
        "expires_at": claims.get("exp"),
    }


def _cookie_signing_key() -> bytes:
    configured = os.getenv("OIDC_COOKIE_SECRET", "").strip()
    if configured:
        return hashlib.sha256(configured.encode("utf-8")).digest()
    return _EPHEMERAL_COOKIE_KEY


def _seal_cookie_payload(payload: dict[str, Any]) -> str:
    raw_json = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    encoded = base64.urlsafe_b64encode(raw_json).decode("ascii")
    sig = hmac.new(_cookie_signing_key(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


def _unseal_cookie_payload(cookie_value: str) -> dict[str, Any] | None:
    if not cookie_value or "." not in cookie_value:
        return None
    encoded, provided_sig = cookie_value.rsplit(".", 1)
    expected_sig = hmac.new(_cookie_signing_key(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    try:
        raw_json = base64.urlsafe_b64decode(encoded.encode("ascii"))
        parsed = json.loads(raw_json.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _extract_credentials(request: Request) -> tuple[str | None, str | None, str | None]:
    """Return `(bearer_token, api_key, session_access_token)` without logging sensitive values."""
    auth_header = request.headers.get("authorization", "")
    bearer: str | None = None
    if auth_header.lower().startswith("bearer "):
        bearer = auth_header[7:].strip() or None
    elif auth_header.strip():
        # Non-Bearer Authorization schemes must be rejected explicitly when sent
        bearer = "__INVALID_SCHEME__"

    api_key = request.headers.get("x-api-key", "").strip() or None
    session_token: str | None = None
    if not bearer and not api_key:
        cookie_val = request.cookies.get(SESSION_COOKIE_NAME, "")
        unsealed = _unseal_cookie_payload(cookie_val)
        if unsealed and isinstance(unsealed.get("access_token"), str):
            session_token = unsealed["access_token"]
    return bearer, api_key, session_token


def authenticate_request(
    request: Request,
    *,
    required_roles: set[str] | None = None,
) -> dict[str, Any]:
    """Authenticate an API caller via OIDC JWT, signed OIDC session cookie, or RBAC API token."""
    bearer, api_key, session_token = _extract_credentials(request)
    rbac_tokens = _load_rbac_tokens()
    oidc_ready = is_oidc_configured()

    if bearer == "__INVALID_SCHEME__":
        raise HTTPException(
            status_code=401,
            detail="Unsupported Authorization scheme. Use 'Authorization: Bearer <jwt>'.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_AUTH_SCHEME"},
        )

    presented_token = bearer or session_token or api_key

    # Explicit non-production demo mode ONLY when no auth backend is configured and no credentials sent
    if not presented_token and is_demo_open_allowed():
        return {
            "authenticated": False,
            "auth_type": "demo-open",
            "subject": "anonymous-demo",
            "roles": {"developer", "platform-admin"},
        }

    if not presented_token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Sign in via /auth/login or supply Authorization: Bearer <token>.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "MISSING_CREDENTIALS"},
        )

    principal: dict[str, Any] | None = None

    if api_key or (presented_token in rbac_tokens):
        matched_meta = rbac_tokens.get(presented_token)
        if matched_meta:
            principal = {
                "authenticated": True,
                "auth_type": "rbac-token",
                "subject": matched_meta["subject"],
                "roles": set(matched_meta["roles"]),
            }

    if principal is None and oidc_ready and (bearer or session_token):
        if not bearer and session_token and request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin", "").strip()
            if origin:
                origin_host = urllib.parse.urlsplit(origin).netloc
                req_host = request.headers.get("host", "") or request.url.netloc
                if origin_host and req_host and origin_host != req_host:
                    raise HTTPException(
                        status_code=403,
                        detail="Cross-origin cookie mutation blocked (CSRF protection).",
                        headers={"X-Auth-Error": "CSRF_ORIGIN_MISMATCH"},
                    )
        principal = verify_jwt_token(presented_token)
    elif principal is None and oidc_ready and api_key and not rbac_tokens:
        raise HTTPException(
            status_code=401,
            detail="Invalid API key.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_CREDENTIALS"},
        )
    elif principal is None:
        if rbac_tokens:
            raise HTTPException(
                status_code=401,
                detail="Invalid credentials.",
                headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "INVALID_CREDENTIALS"},
            )
        raise HTTPException(
            status_code=401,
            detail="Authentication failed: OIDC provider is not configured to validate presented token.",
            headers={"WWW-Authenticate": "Bearer", "X-Auth-Error": "AUTH_NOT_CONFIGURED"},
        )

    if required_roles:
        user_roles = set(principal.get("roles", set()))
        if not (user_roles & required_roles):
            raise HTTPException(
                status_code=403,
                detail=f"RBAC denied: requires one of roles {sorted(required_roles)}.",
                headers={"X-Auth-Error": "FORBIDDEN_ROLE"},
            )

    return principal


def resolve_optional_principal(request: Request) -> dict[str, Any]:
    """Return current authentication state without raising HTTP errors (used by /auth/me and portal UI)."""
    status = auth_mode_status()
    bearer, api_key, session_token = _extract_credentials(request)
    if not (bearer or api_key or session_token):
        return {
            "authenticated": False,
            "subject": "anonymous-demo" if status["demo_open_allowed"] else "anonymous",
            "roles": ["developer", "platform-admin"] if status["demo_open_allowed"] else [],
            **status,
        }
    try:
        principal = authenticate_request(request)
        return {
            "authenticated": bool(principal.get("authenticated")),
            "auth_type": principal.get("auth_type"),
            "subject": principal.get("subject"),
            "email": principal.get("email"),
            "roles": sorted(principal.get("roles", set())),
            "expires_at": principal.get("expires_at"),
            **status,
        }
    except HTTPException as exc:
        return {
            "authenticated": False,
            "subject": "anonymous",
            "roles": [],
            "error": str(exc.detail),
            **status,
        }


def _external_redirect_uri(request: Request) -> str:
    explicit = os.getenv("OIDC_REDIRECT_URI", "").strip()
    if explicit:
        return explicit
    return str(request.url_for("auth_callback"))


def _authorization_endpoint() -> str:
    explicit = os.getenv("OIDC_AUTHORIZATION_ENDPOINT", "").strip()
    if explicit:
        return explicit
    discovery = _get_oidc_discovery()
    issuer = _primary_oidc_issuer()
    discovered = discovery.get("authorization_endpoint")
    if isinstance(discovered, str) and discovered.strip():
        # Rewrite internal docker hostname to browser-facing OIDC_ISSUER_URL if OIDC_INTERNAL_URL is set
        internal = _internal_oidc_base()
        if internal and issuer and discovered.startswith(internal):
            return issuer + discovered[len(internal) :]
        return discovered.strip()
    if issuer:
        return f"{issuer}/protocol/openid-connect/auth"
    return ""


def _token_endpoint() -> str:
    explicit = os.getenv("OIDC_TOKEN_ENDPOINT", "").strip()
    if explicit:
        return explicit
    discovery = _get_oidc_discovery()
    if isinstance(discovery.get("token_endpoint"), str) and discovery["token_endpoint"].strip():
        return discovery["token_endpoint"].strip()
    base = _internal_oidc_base()
    if base:
        return f"{base}/protocol/openid-connect/token"
    return ""


def _end_session_endpoint() -> str:
    explicit = os.getenv("OIDC_END_SESSION_ENDPOINT", "").strip()
    if explicit:
        return explicit
    discovery = _get_oidc_discovery()
    issuer = _primary_oidc_issuer()
    discovered = discovery.get("end_session_endpoint")
    if isinstance(discovered, str) and discovered.strip():
        internal = _internal_oidc_base()
        if internal and issuer and discovered.startswith(internal):
            return issuer + discovered[len(internal) :]
        return discovered.strip()
    if issuer:
        return f"{issuer}/protocol/openid-connect/logout"
    return ""


def build_login_redirect(request: Request) -> RedirectResponse:
    """Start OIDC Authorization Code + PKCE S256 browser login flow."""
    auth_url = _authorization_endpoint()
    if not auth_url:
        raise HTTPException(
            status_code=503,
            detail="OIDC login is unavailable because OIDC_ISSUER_URL is not configured.",
        )

    state = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(24)
    code_verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    redirect_uri = _external_redirect_uri(request)

    params = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": _oidc_client_id(),
            "redirect_uri": redirect_uri,
            "scope": os.getenv("OIDC_SCOPES", "openid profile email"),
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    tx_cookie = _seal_cookie_payload(
        {
            "state": state,
            "nonce": nonce,
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri,
            "exp": int(time.time()) + 600,
        }
    )
    resp = RedirectResponse(url=f"{auth_url}?{params}", status_code=302)
    is_https = request.url.scheme == "https"
    resp.set_cookie(
        key=OIDC_TX_COOKIE_NAME,
        value=tx_cookie,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )
    return resp


def handle_oidc_callback(request: Request) -> Response:
    """Complete OIDC Authorization Code exchange, verify JWT, and issue HttpOnly session cookie."""
    oauth_error = request.query_params.get("error")
    if oauth_error:
        raise HTTPException(status_code=401, detail=f"OIDC provider returned error: {oauth_error}")

    code = request.query_params.get("code", "").strip()
    state = request.query_params.get("state", "").strip()
    tx = _unseal_cookie_payload(request.cookies.get(OIDC_TX_COOKIE_NAME, ""))
    if not code or not state or not tx:
        raise HTTPException(status_code=400, detail="Missing or invalid OIDC login transaction state.")
    if int(tx.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=401, detail="OIDC login transaction expired. Retry /auth/login.")
    if not hmac.compare_digest(state, str(tx.get("state", ""))):
        raise HTTPException(status_code=401, detail="OIDC state mismatch (CSRF protection triggered).")

    token_url = _token_endpoint()
    if not token_url:
        raise HTTPException(status_code=503, detail="OIDC token endpoint is not configured.")

    form_data = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": _oidc_client_id(),
        "redirect_uri": str(tx.get("redirect_uri") or _external_redirect_uri(request)),
        "code_verifier": str(tx.get("code_verifier", "")),
    }
    client_secret = os.getenv("OIDC_CLIENT_SECRET", "").strip()
    if client_secret:
        form_data["client_secret"] = client_secret

    try:
        token_resp = _http_json(token_url, method="POST", form_data=form_data)
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=401, detail=f"OIDC code exchange rejected (HTTP {exc.code}).") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Failed contacting OIDC token endpoint.") from exc

    access_token = str(token_resp.get("access_token") or "").strip()
    id_token = str(token_resp.get("id_token") or "").strip()
    if id_token:
        verify_jwt_token(id_token, expected_nonce=str(tx.get("nonce", "")))
    if not access_token:
        raise HTTPException(status_code=401, detail="OIDC token response did not include an access_token.")

    principal = verify_jwt_token(access_token)
    expires_at = int(principal.get("expires_at") or (int(time.time()) + 300))
    max_age = max(60, min(3600, expires_at - int(time.time())))

    sealed_session = _seal_cookie_payload(
        {
            "access_token": access_token,
            "subject": principal.get("subject"),
            "exp": expires_at,
        }
    )
    resp: Response
    if "application/json" in request.headers.get("accept", "").lower():
        resp = JSONResponse(
            {
                "authenticated": True,
                "subject": principal.get("subject"),
                "roles": sorted(principal.get("roles", set())),
                "expires_at": expires_at,
            }
        )
    else:
        resp = RedirectResponse(url="/", status_code=302)

    is_https = request.url.scheme == "https"
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=sealed_session,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )
    resp.delete_cookie(OIDC_TX_COOKIE_NAME, path="/")
    return resp


def handle_logout(request: Request) -> Response:
    """Clear local OIDC session cookies and optionally redirect to IdP end_session_endpoint."""
    should_idp_redirect = request.query_params.get("idp", "").lower() in TRUTHY_VALUES
    end_session = _end_session_endpoint()
    post_logout_uri = str(request.base_url).rstrip("/") + "/"

    resp: Response
    if should_idp_redirect and end_session:
        params = urllib.parse.urlencode(
            {
                "client_id": _oidc_client_id(),
                "post_logout_redirect_uri": post_logout_uri,
            }
        )
        resp = RedirectResponse(url=f"{end_session}?{params}", status_code=302)
    elif "text/html" in request.headers.get("accept", "").lower() and request.method == "GET":
        resp = RedirectResponse(url="/", status_code=302)
    else:
        resp = JSONResponse({"authenticated": False, "logged_out": True})

    resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
    resp.delete_cookie(OIDC_TX_COOKIE_NAME, path="/")
    return resp
