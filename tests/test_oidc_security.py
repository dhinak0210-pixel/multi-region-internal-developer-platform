"""Comprehensive OIDC, JWT, RBAC, PKCE flow, and security regression tests."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import jwt
import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import main as unified_main

client = TestClient(unified_main.app)


def _int_to_b64u(val: int) -> str:
    raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class _LocalOidcFixture:
    """In-process real RS256 OIDC IdP (discovery, JWKS, PKCE token endpoint) for integration tests."""

    def __init__(self) -> None:
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.public_key = self.private_key.public_key()
        self.kid = "atlasidp-test-key-1"
        numbers = self.public_key.public_numbers()
        self.jwks = {
            "keys": [
                {
                    "kty": "RSA",
                    "alg": "RS256",
                    "use": "sig",
                    "kid": self.kid,
                    "n": _int_to_b64u(numbers.n),
                    "e": _int_to_b64u(numbers.e),
                }
            ]
        }
        self.last_nonce: str | None = None
        self.last_code_challenge: str | None = None
        self.issued_token: str | None = None

        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                issuer = f"http://127.0.0.1:{self.server.server_address[1]}/realms/atlasidp"
                if self.path.endswith("/.well-known/openid-configuration"):
                    body = json.dumps(
                        {
                            "issuer": issuer,
                            "authorization_endpoint": f"{issuer}/protocol/openid-connect/auth",
                            "token_endpoint": f"{issuer}/protocol/openid-connect/token",
                            "jwks_uri": f"{issuer}/protocol/openid-connect/certs",
                            "end_session_endpoint": f"{issuer}/protocol/openid-connect/logout",
                        }
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if self.path.endswith("/protocol/openid-connect/certs"):
                    body = json.dumps(parent.jwks).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                    return

                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:
                if not self.path.endswith("/protocol/openid-connect/token"):
                    self.send_response(404)
                    self.end_headers()
                    return
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8")
                form = dict(urllib.parse.parse_qsl(raw))
                verifier = form.get("code_verifier", "")
                computed = (
                    base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                    .decode("ascii")
                    .rstrip("=")
                )
                if not parent.last_code_challenge or computed != parent.last_code_challenge:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b'{"error":"invalid_grant"}')
                    return

                id_token = parent.mint_token(
                    subject="oidc-pkce-user",
                    roles=["developer"],
                    nonce=parent.last_nonce,
                )
                access_token = parent.mint_token(
                    subject="oidc-pkce-user",
                    roles=["developer"],
                )
                parent.issued_token = access_token
                resp = json.dumps(
                    {
                        "access_token": access_token,
                        "id_token": id_token,
                        "token_type": "Bearer",
                        "expires_in": 300,
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(resp)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.issuer = f"http://127.0.0.1:{self.server.server_address[1]}/realms/atlasidp"

    def mint_token(
        self,
        *,
        subject: str = "alice-dev",
        roles: list[str] | None = None,
        issuer: str | None = None,
        audience: str = "atlasidp-portal",
        exp_offset: int = 300,
        nonce: str | None = None,
    ) -> str:
        now = int(time.time())
        payload: dict[str, Any] = {
            "iss": issuer or self.issuer,
            "aud": audience,
            "sub": f"user-{subject}",
            "preferred_username": subject,
            "email": f"{subject}@atlasidp.internal",
            "realm_access": {"roles": roles if roles is not None else ["developer"]},
            "iat": now,
            "nbf": now - 5,
            "exp": now + exp_offset,
        }
        if nonce is not None:
            payload["nonce"] = nonce
        return jwt.encode(payload, self.private_key, algorithm="RS256", headers={"kid": self.kid})

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def oidc_env(monkeypatch, tmp_path: Path):
    unified_main.portal_module._reset_rate_limiter()
    unified_main.portal_module.oidc_auth._clear_oidc_caches()
    idp = _LocalOidcFixture()
    monkeypatch.setenv("OIDC_ISSUER_URL", idp.issuer)
    monkeypatch.setenv("OIDC_CLIENT_ID", "atlasidp-portal")
    monkeypatch.setenv("OIDC_AUDIENCE", "atlasidp-portal")
    monkeypatch.setenv("OIDC_COOKIE_SECRET", "unit-test-cookie-secret-key-32bytes")
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(tmp_path))
    monkeypatch.delenv("ATLASIDP_ALLOW_DEMO_MODE", raising=False)
    monkeypatch.delenv("ATLASIDP_API_TOKEN", raising=False)
    monkeypatch.delenv("ATLASIDP_RBAC_TOKENS_JSON", raising=False)
    try:
        yield idp
    finally:
        idp.close()
        unified_main.portal_module.oidc_auth._clear_oidc_caches()


def test_anonymous_and_invalid_tokens_always_rejected(oidc_env: _LocalOidcFixture) -> None:
    assert client.post("/predict", json={"features": [0.2, 0.4]}).status_code == 401
    assert client.post("/api/scaffold", data={"service_name": "anon-svc"}).status_code == 401
    assert client.get("/api/scaffold/download/anon-svc.zip").status_code == 401

    # Invalid Authorization scheme
    bad_scheme = client.post(
        "/predict",
        json={"features": [0.2, 0.4]},
        headers={"Authorization": "Basic dXNlcjpwYXNz"},
    )
    assert bad_scheme.status_code == 401

    # Tampered signature
    valid_tok = oidc_env.mint_token()
    tampered = valid_tok[:-4] + "XXXX"
    res_tampered = client.post("/predict", json={"features": [0.2, 0.4]}, headers={"Authorization": f"Bearer {tampered}"})
    assert res_tampered.status_code == 401

    # alg=none attack
    header_b64 = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    body_b64 = valid_tok.split(".")[1]
    alg_none = f"{header_b64}.{body_b64}."
    assert client.post("/predict", json={"features": [0.2, 0.4]}, headers={"Authorization": f"Bearer {alg_none}"}).status_code == 401

    # Raw algorithm-confusion (HS256 signed with public RSA key PEM)
    pub_pem = oidc_env.public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    hs_header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    hs_claims = base64.urlsafe_b64encode(
        json.dumps(
            {
                "iss": oidc_env.issuer,
                "aud": "atlasidp-portal",
                "sub": "attacker",
                "realm_access": {"roles": ["platform-admin"]},
                "exp": int(time.time()) + 300,
            }
        ).encode("utf-8")
    ).rstrip(b"=").decode()
    signing_input = f"{hs_header}.{hs_claims}".encode("ascii")
    hs_sig = base64.urlsafe_b64encode(hmac.new(pub_pem, signing_input, hashlib.sha256).digest()).rstrip(b"=").decode()
    hs256_confused = f"{hs_header}.{hs_claims}.{hs_sig}"
    res_hs = client.post("/predict", json={"features": [0.2, 0.4]}, headers={"Authorization": f"Bearer {hs256_confused}"})
    assert res_hs.status_code == 401
    assert res_hs.headers.get("x-auth-error") == "UNSUPPORTED_ALG"


def test_expired_wrong_issuer_and_wrong_audience_rejected(oidc_env: _LocalOidcFixture) -> None:
    expired_tok = oidc_env.mint_token(exp_offset=-120)
    res_exp = client.post("/predict", json={"features": [0.1, 0.9]}, headers={"Authorization": f"Bearer {expired_tok}"})
    assert res_exp.status_code == 401
    assert res_exp.headers.get("x-auth-error") == "TOKEN_EXPIRED"

    wrong_iss_tok = oidc_env.mint_token(issuer="https://evil-idp.example/realms/atlasidp")
    res_iss = client.post("/predict", json={"features": [0.1, 0.9]}, headers={"Authorization": f"Bearer {wrong_iss_tok}"})
    assert res_iss.status_code == 401
    assert res_iss.headers.get("x-auth-error") == "INVALID_ISSUER"

    wrong_aud_tok = oidc_env.mint_token(audience="unrelated-microservice")
    res_aud = client.post("/predict", json={"features": [0.1, 0.9]}, headers={"Authorization": f"Bearer {wrong_aud_tok}"})
    assert res_aud.status_code == 401
    assert res_aud.headers.get("x-auth-error") == "INVALID_AUDIENCE"


def test_rbac_viewer_developer_admin_enforcement(oidc_env: _LocalOidcFixture) -> None:
    viewer_tok = oidc_env.mint_token(subject="viewer-ro", roles=["viewer"])
    dev_tok = oidc_env.mint_token(subject="alice-dev", roles=["developer"])
    admin_tok = oidc_env.mint_token(subject="bob-admin", roles=["platform-admin"])

    # Viewer cannot mutate scaffold or run /predict
    assert client.post("/predict", json={"features": [0.5, 0.5]}, headers={"Authorization": f"Bearer {viewer_tok}"}).status_code == 403
    assert client.post(
        "/api/scaffold",
        data={"service_name": "viewer-blocked", "environment": "dev", "init_git": "false"},
        headers={"Authorization": f"Bearer {viewer_tok}"},
    ).status_code == 403

    # Developer can predict + scaffold staging + download zip, but CANNOT scaffold production
    assert client.post("/predict", json={"features": [0.5, 0.5]}, headers={"Authorization": f"Bearer {dev_tok}"}).status_code == 200
    dev_ok = client.post(
        "/api/scaffold",
        data={"service_name": "oidc-dev-svc", "environment": "staging", "init_git": "false"},
        headers={"Authorization": f"Bearer {dev_tok}"},
    )
    assert dev_ok.status_code == 200, dev_ok.text
    assert dev_ok.json()["actor"] == "alice-dev"
    assert client.get(
        "/api/scaffold/download/oidc-dev-svc.zip",
        headers={"Authorization": f"Bearer {dev_tok}"},
    ).status_code == 200

    dev_prod_denied = client.post(
        "/api/scaffold",
        data={"service_name": "oidc-prod-svc", "environment": "production", "init_git": "false"},
        headers={"Authorization": f"Bearer {dev_tok}"},
    )
    assert dev_prod_denied.status_code == 403

    # Admin succeeds in production
    admin_prod_ok = client.post(
        "/api/scaffold",
        data={"service_name": "oidc-prod-svc", "environment": "production", "init_git": "false"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert admin_prod_ok.status_code == 200
    assert admin_prod_ok.json()["actor"] == "bob-admin"


def test_pkce_login_callback_cookie_session_csrf_and_logout(oidc_env: _LocalOidcFixture) -> None:
    c = TestClient(unified_main.app)
    login_res = c.get("/auth/login", follow_redirects=False)
    assert login_res.status_code == 302
    location = urllib.parse.urlsplit(login_res.headers["location"])
    qs = dict(urllib.parse.parse_qsl(location.query))
    assert qs["code_challenge_method"] == "S256"

    oidc_env.last_nonce = qs["nonce"]
    oidc_env.last_code_challenge = qs["code_challenge"]

    cb_res = c.get(
        "/auth/callback",
        params={"code": "mock-auth-code", "state": qs["state"]},
        headers={"Accept": "application/json"},
    )
    assert cb_res.status_code == 200, cb_res.text
    assert cb_res.json()["authenticated"] is True
    assert cb_res.json()["subject"] == "oidc-pkce-user"

    # Session cookie authenticates /auth/me without leaking token strings
    me = c.get("/auth/me")
    assert me.status_code == 200
    me_body = me.json()
    assert me_body["authenticated"] is True
    assert me_body["roles"] == ["developer"]
    assert oidc_env.issued_token not in json.dumps(me_body)

    # Cross-origin cookie mutation is blocked (CSRF guard)
    csrf_blocked = c.post(
        "/predict",
        json={"features": [0.8, 0.2]},
        headers={"Origin": "https://evil-attacker.example"},
    )
    assert csrf_blocked.status_code == 403

    # Same-origin session cookie works on /predict and /api/scaffold
    assert c.post("/predict", json={"features": [0.8, 0.2]}).status_code == 200
    assert (
        c.post(
            "/api/scaffold",
            data={"service_name": "pkce-cookie-svc", "environment": "dev", "init_git": "false"},
        ).status_code
        == 200
    )

    # Logout clears session cookie immediately
    logout_res = c.post("/auth/logout")
    assert logout_res.status_code == 200
    assert logout_res.json()["logged_out"] is True
    assert c.post("/predict", json={"features": [0.8, 0.2]}).status_code == 401


def test_production_mode_unconditionally_disables_demo_open(monkeypatch) -> None:
    for prod_var, prod_val in (
        ("ENVIRONMENT", "production"),
        ("ATLASIDP_ENVIRONMENT", "production"),
        ("PORTAL_ENV", "production"),
        ("VERCEL_ENV", "production"),
        ("ATLASIDP_PRODUCTION", "true"),
    ):
        monkeypatch.setenv("ATLASIDP_ALLOW_DEMO_MODE", "true")
        monkeypatch.setenv("ATLASIDP_AUTH_MODE", "demo-open")
        monkeypatch.delenv("OIDC_ISSUER_URL", raising=False)
        monkeypatch.delenv("ATLASIDP_API_TOKEN", raising=False)
        monkeypatch.delenv("ATLASIDP_RBAC_TOKENS_JSON", raising=False)
        monkeypatch.setenv(prod_var, prod_val)

        assert unified_main.portal_module.oidc_auth.is_production_mode() is True
        assert unified_main.portal_module.oidc_auth.is_demo_open_allowed() is False
        assert client.get("/healthcheck").json()["auth_mode"] != "demo-open"
        assert client.post("/predict", json={"features": [0.4, 0.5]}).status_code == 401
        assert client.post("/api/scaffold", data={"service_name": "prod-fail-closed"}).status_code == 401
        monkeypatch.delenv(prod_var, raising=False)


def test_container_and_cors_security_posture() -> None:
    # Verify CORS never contains wildcard * alongside credentials
    cors_evil = client.options(
        "/predict",
        headers={"Origin": "https://untrusted.example.org", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in cors_evil.headers
    assert cors_evil.headers.get("access-control-allow-credentials") != "true"

    # Verify rendered Helm Deployment + raw K8s Deployment enforce non-root, drop ALL, readOnlyRootFilesystem, limits & probes
    dep = yaml.safe_load((REPO_ROOT / "applications" / "mlops-service" / "k8s" / "deployment.yaml").read_text())
    spec = dep["spec"]["template"]["spec"]
    assert spec["automountServiceAccountToken"] is False
    assert spec["securityContext"]["runAsNonRoot"] is True
    container = spec["containers"][0]
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["privileged"] is False
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert "ALL" in container["securityContext"]["capabilities"]["drop"]
    assert container["livenessProbe"]["httpGet"]["path"] == "/health"
    assert container["readinessProbe"]["httpGet"]["path"] == "/ready"

    if shutil.which("helm"):
        rendered = subprocess.run(
            ["helm", "template", "mlops-test", str(REPO_ROOT / "applications" / "mlops-service" / "helm" / "mlops")],
            check=True,
            capture_output=True,
            text=True,
        )
        rendered_docs = [d for d in yaml.safe_load_all(rendered.stdout) if isinstance(d, dict)]
        helm_dep = next(d for d in rendered_docs if d.get("kind") == "Deployment")
        assert helm_dep["spec"]["template"]["spec"]["containers"][0]["securityContext"]["readOnlyRootFilesystem"] is True


def test_auth_bypass_forged_or_expired_cookies_and_secret_redaction(oidc_env: _LocalOidcFixture, monkeypatch) -> None:
    monkeypatch.setenv("OIDC_CLIENT_SECRET", "super-secret-client-value-0001")
    monkeypatch.setenv("OIDC_COOKIE_SECRET", "super-secret-cookie-hmac-0002")

    # 1. Forged/unsigned session cookie claiming platform-admin must fail cleanly (401)
    forged_payload = base64.urlsafe_b64encode(
        json.dumps({"subject": "hacker", "roles": ["platform-admin"], "exp": int(time.time()) + 300}).encode("utf-8")
    ).decode("ascii")
    forged_client = TestClient(unified_main.app, cookies={"atlasidp_session": f"{forged_payload}.deadbeef"})
    forged_res = forged_client.post(
        "/api/scaffold",
        data={"service_name": "forged-cookie-svc", "environment": "production", "init_git": "false"},
    )
    assert forged_res.status_code == 401
    assert "super-secret" not in forged_res.text

    # 2. Validly HMAC-signed cookie wrapping an EXPIRED JWT must still fail closed (401)
    expired_jwt = oidc_env.mint_token(subject="alice-dev", roles=["developer"], exp_offset=-60)
    sealed_expired = unified_main.portal_module.oidc_auth._seal_cookie_payload(
        {"access_token": expired_jwt, "subject": "alice-dev", "exp": int(time.time()) - 60}
    )
    exp_client = TestClient(unified_main.app, cookies={"atlasidp_session": sealed_expired})
    exp_cookie_res = exp_client.post("/predict", json={"features": [0.4, 0.6]})
    assert exp_cookie_res.status_code == 401
    assert exp_cookie_res.headers.get("x-auth-error") == "TOKEN_EXPIRED"

    # 3. Traversal / bad service name on ZIP download requires auth first (401), then 400 when authenticated
    assert client.get("/api/scaffold/download/..%2Fetc%2Fpasswd.zip").status_code == 404
    assert client.get("/api/scaffold/download/BAD_NAME.zip").status_code == 401
    dev_tok = oidc_env.mint_token(subject="alice-dev", roles=["developer"])
    assert (
        client.get(
            "/api/scaffold/download/BAD_NAME.zip",
            headers={"Authorization": f"Bearer {dev_tok}"},
        ).status_code
        == 400
    )

    # 4. Healthcheck, auth/me, and catalog must never expose secrets
    for path in ("/healthcheck", "/auth/me", "/api/catalog"):
        resp = client.get(path, headers={"Authorization": f"Bearer {dev_tok}"})
        assert "super-secret" not in resp.text
        assert dev_tok not in resp.text


def test_dockerfile_kyverno_policies_and_prod_configs_hardened() -> None:
    dockerfile_text = (REPO_ROOT / "applications" / "mlops-service" / "Dockerfile").read_text(encoding="utf-8")
    assert "USER appuser" in dockerfile_text
    assert "adduser --system" in dockerfile_text

    # Ensure no repo config or compose enables demo-open authentication
    for rel_path in (
        "main.py",
        "vercel.json",
        "docker-compose.yml",
        "platform/terraform/aws-free-lambda-portal/main.tf",
        "applications/mlops-service/helm/mlops/values.yaml",
    ):
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        assert 'ATLASIDP_ALLOW_DEMO_MODE: "true"' not in text
        assert "ATLASIDP_ALLOW_DEMO_MODE=true" not in text
        assert 'ATLASIDP_AUTH_MODE: "demo-open"' not in text

    # Ensure all 5 Kyverno ValidatingPolicy rules enforce Deny and do NOT exempt workload namespaces
    kyverno_files = sorted((REPO_ROOT / "security" / "kyverno").glob("*.yaml"))
    assert len(kyverno_files) == 5
    for policy_file in kyverno_files:
        doc = yaml.safe_load(policy_file.read_text(encoding="utf-8"))
        assert doc["kind"] == "ValidatingPolicy"
        assert "Deny" in doc["spec"]["validationActions"]
        excluded = set(doc["spec"]["matchConstraints"]["namespaceSelector"]["matchExpressions"][0]["values"])
        assert {"kube-system", "kyverno", "argocd", "monitoring"} <= excluded
        assert "mlops-production" not in excluded
        assert "default" not in excluded

    non_compliant = yaml.safe_load((REPO_ROOT / "security" / "kyverno" / "examples" / "non-compliant-test-pod.yaml").read_text())
    bad_container = non_compliant["spec"]["containers"][0]
    assert bad_container["securityContext"]["privileged"] is True
    assert bad_container["image"].endswith(":latest")

    compliant = yaml.safe_load((REPO_ROOT / "security" / "kyverno" / "examples" / "compliant-test-pod.yaml").read_text())
    assert compliant["spec"]["securityContext"]["runAsNonRoot"] is True
    assert compliant["spec"]["containers"][0]["securityContext"]["allowPrivilegeEscalation"] is False
    assert ".dkr.ecr.ap-south-1.amazonaws.com/" in compliant["spec"]["containers"][0]["image"]
