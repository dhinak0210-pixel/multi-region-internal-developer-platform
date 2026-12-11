#!/usr/bin/env bash
# Provision RBAC test users in local Keycloak via Admin REST API using env-supplied passwords (zero hardcoded secrets).
set -euo pipefail

KEYCLOAK_URL="${KEYCLOAK_URL:-http://127.0.0.1:8080}"
KEYCLOAK_ADMIN_USER="${KC_BOOTSTRAP_ADMIN_USERNAME:-admin}"
KEYCLOAK_ADMIN_PASS="${KC_BOOTSTRAP_ADMIN_PASSWORD:?Set KC_BOOTSTRAP_ADMIN_PASSWORD in your environment (never commit secrets)}"
DEV_PASSWORD="${ATLASIDP_OIDC_DEV_PASSWORD:?Set ATLASIDP_OIDC_DEV_PASSWORD}"
ADMIN_PASSWORD="${ATLASIDP_OIDC_ADMIN_PASSWORD:-${DEV_PASSWORD}}"
VIEWER_PASSWORD="${ATLASIDP_OIDC_VIEWER_PASSWORD:-${DEV_PASSWORD}}"
REALM_NAME="${KEYCLOAK_REALM:-atlasidp}"

export KEYCLOAK_URL KEYCLOAK_ADMIN_USER KEYCLOAK_ADMIN_PASS REALM_NAME
export DEV_PASSWORD ADMIN_PASSWORD VIEWER_PASSWORD

python3 - <<'PY'
import json
import os
import urllib.error
import urllib.parse
import urllib.request

base_url = os.environ["KEYCLOAK_URL"].rstrip("/")
realm = os.environ["REALM_NAME"]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api_call(method: str, path: str, *, token: str | None = None, payload: object = None, form: dict[str, str] | None = None):
    headers = {"Accept": "application/json"}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    with opener.open(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, (json.loads(raw) if raw.strip() else None)


_, tok_resp = api_call(
    "POST",
    "/realms/master/protocol/openid-connect/token",
    form={
        "grant_type": "password",
        "client_id": "admin-cli",
        "username": os.environ["KEYCLOAK_ADMIN_USER"],
        "password": os.environ["KEYCLOAK_ADMIN_PASS"],
    },
)
admin_token = tok_resp["access_token"]

_, all_roles = api_call("GET", f"/admin/realms/{realm}/roles", token=admin_token)
role_map = {r["name"]: r for r in all_roles}


def ensure_user(username: str, email: str, password: str, role_names: list[str]) -> None:
    _, existing = api_call(
        "GET",
        f"/admin/realms/{realm}/users?username={urllib.parse.quote(username)}&exact=true",
        token=admin_token,
    )
    if existing:
        user_id = existing[0]["id"]
    else:
        api_call(
            "POST",
            f"/admin/realms/{realm}/users",
            token=admin_token,
            payload={
                "username": username,
                "email": email,
                "firstName": username,
                "lastName": "AtlasIDP",
                "enabled": True,
                "emailVerified": True,
            },
        )
        _, created = api_call(
            "GET",
            f"/admin/realms/{realm}/users?username={urllib.parse.quote(username)}&exact=true",
            token=admin_token,
        )
        user_id = created[0]["id"]

    api_call(
        "PUT",
        f"/admin/realms/{realm}/users/{user_id}/reset-password",
        token=admin_token,
        payload={"type": "password", "value": password, "temporary": False},
    )
    role_objs = [
        {"id": role_map[r]["id"], "name": role_map[r]["name"]}
        for r in role_names
        if r in role_map
    ]
    if role_objs:
        api_call(
            "POST",
            f"/admin/realms/{realm}/users/{user_id}/role-mappings/realm",
            token=admin_token,
            payload=role_objs,
        )
    print(f"Provisioned user={username} roles={','.join(role_names)}")


ensure_user("alice-dev", "alice@atlasidp.internal", os.environ["DEV_PASSWORD"], ["developer"])
ensure_user("bob-admin", "bob@atlasidp.internal", os.environ["ADMIN_PASSWORD"], ["platform-admin", "developer"])
ensure_user("viewer-ro", "viewer@atlasidp.internal", os.environ["VIEWER_PASSWORD"], ["viewer"])
PY
