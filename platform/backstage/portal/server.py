"""Local zero-cost AtlasIDP Self-Service Developer Portal (Backstage-compatible).

Reads Backstage catalog definitions (`platform/backstage/catalog-entities.yaml`,
`applications/mlops-service/catalog-info.yaml`) and software template metadata
(`platform/templates/mlops-service/template.yaml`), exposes a web UI on port 7007,
and scaffolds real MLOps services from `platform/templates/mlops-service/skeleton/`.
"""

from __future__ import annotations

import html
import io
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from collections import defaultdict, deque
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from jinja2 import Environment, FileSystemLoader
from starlette.datastructures import FormData

PORTAL_DIR = Path(__file__).resolve().parent
if str(PORTAL_DIR) not in sys.path:
    sys.path.insert(0, str(PORTAL_DIR))

import live_catalog
import oidc_auth
import resource_limits

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_DIR = REPO_ROOT / "platform" / "templates" / "mlops-service"
SKELETON_DIR = TEMPLATE_DIR / "skeleton"
CATALOG_ENTITIES_PATH = REPO_ROOT / "platform" / "backstage" / "catalog-entities.yaml"
REF_COMPONENT_PATH = REPO_ROOT / "applications" / "mlops-service" / "catalog-info.yaml"
DEFAULT_OUTPUT_BASE = REPO_ROOT / "generated-services"
CLOUD_OUTPUT_BASE = Path("/tmp/atlasidp-generated-services")
GITHUB_REPO_URL = "https://github.com/dhinak0210-pixel/multi-region-internal-developer-platform"
GITHUB_PAGES_URL = "https://dhinak0210-pixel.github.io/multi-region-internal-developer-platform/"

VALID_ENVIRONMENTS = {"dev", "staging", "production"}
VALID_AWS_REGIONS = {"ap-south-1", "ap-southeast-2"}
VALID_APP_TYPES = {"inference-api", "batch-scoring"}
VALID_STRATEGIES = {"canary", "rolling"}
VALID_IAM_PROFILES = {"read-only-artifacts", "read-write-artifacts", "minimal-metrics"}
MAX_CLOUD_SCAFFOLD_DIRS = 50

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _is_cloud_runtime() -> bool:
    """Return True when running in a stateless PaaS container/serverless environment."""
    return bool(os.getenv("VERCEL") or os.getenv("RENDER") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


def _portal_environment() -> str:
    """Resolve runtime portal environment label instead of hardcoding `atlasidp-local`."""
    override = os.getenv("PORTAL_ENV")
    if override:
        return override
    if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return "aws-lambda"
    if os.getenv("VERCEL"):
        return "vercel"
    if os.getenv("RENDER"):
        return "render"
    return "atlasidp-local"


def _get_output_base() -> Path:
    """Resolve a writable directory for scaffolded service previews."""
    override = os.getenv("ATLASIDP_OUTPUT_BASE")
    if override:
        return Path(override)
    if _is_cloud_runtime():
        return CLOUD_OUTPUT_BASE
    return DEFAULT_OUTPUT_BASE


def _parse_bool(value: str | bool, field_name: str) -> bool:
    """Parse boolean form strings strictly, rejecting arbitrary values."""
    if isinstance(value, bool):
        return value
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    raise HTTPException(
        status_code=400,
        detail=f"Invalid boolean value for {field_name}: {value!r}",
    )


def _rate_limit_per_min() -> int:
    try:
        return max(1, int(os.getenv("ATLASIDP_RATE_LIMIT_PER_MIN", "60")))
    except ValueError:
        return 60


def _reset_rate_limiter() -> None:
    """Clear in-memory sliding-window buckets (used in unit tests)."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _enforce_rate_limit(request: Request) -> None:
    """Apply sliding-window per-IP rate limiting cleanly using stdlib structures."""
    limit = _rate_limit_per_min()
    now = time.monotonic()
    cutoff = now - 60.0
    key = f"{_client_ip(request)}:{request.url.path}"
    with _RATE_LOCK:
        bucket = _RATE_BUCKETS[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({limit} requests/min). Retry shortly.",
                headers={"Retry-After": "60"},
            )
        bucket.append(now)


def _load_rbac_tokens() -> dict[str, dict[str, Any]]:
    """Delegate RBAC static token loading to oidc_auth."""
    return oidc_auth._load_rbac_tokens()


def _auth_mode() -> str:
    return str(oidc_auth.auth_mode_status()["mode"])


def _scaffold_base_roles() -> set[str]:
    raw = os.getenv("ATLASIDP_SCAFFOLD_ROLES", "developer,platform-admin")
    roles = {r.strip() for r in raw.split(",") if r.strip()}
    return roles or {"developer", "platform-admin"}


def _predict_roles() -> set[str]:
    raw = os.getenv("ATLASIDP_PREDICT_ROLES", "developer,platform-admin,mlops-operator")
    roles = {r.strip() for r in raw.split(",") if r.strip()}
    return roles or {"developer", "platform-admin", "mlops-operator"}


def require_scaffold_access(request: Request) -> dict[str, Any]:
    """Authenticate /api/scaffold callers via OIDC JWT, session cookie, or RBAC token."""
    return oidc_auth.authenticate_request(request, required_roles=_scaffold_base_roles())


def require_predict_access(request: Request) -> dict[str, Any]:
    """Authenticate /predict callers via OIDC JWT, session cookie, or RBAC token."""
    return oidc_auth.authenticate_request(request, required_roles=_predict_roles())


app = FastAPI(title="AtlasIDP Developer Portal", version="1.1.0")


def _load_catalog() -> dict[str, Any]:
    """Build live developer catalog combining static YAML metadata and live cluster/Prometheus integrations."""
    return live_catalog.build_live_catalog()


SKIP_PARTS = {"__pycache__", ".pytest_cache", ".git", ".venv"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def _enforce_cloud_storage_budget(output_base: Path, target_dir: Path) -> None:
    """Prevent `/tmp` exhaustion in stateless cloud previews by bounding stored scaffolds."""
    if not _is_cloud_runtime() or not output_base.exists() or target_dir.exists():
        return
    existing = [p for p in output_base.iterdir() if p.is_dir()]
    if len(existing) >= MAX_CLOUD_SCAFFOLD_DIRS:
        oldest = min(existing, key=lambda p: p.stat().st_mtime)
        shutil.rmtree(oldest, ignore_errors=True)


def _render_skeleton(values: dict[str, Any], output_dir: Path) -> list[str]:
    terraform_enabled = bool(
        values.get("enable_s3_bucket")
        or values.get("enable_ecr_repository")
        or values.get("enable_iam_role")
    )
    if not terraform_enabled and (output_dir / "terraform").exists():
        shutil.rmtree(output_dir / "terraform")

    env = Environment(
        loader=FileSystemLoader(str(SKELETON_DIR)),
        variable_start_string="${{",
        variable_end_string="}}",
        block_start_string="{%",
        block_end_string="%}",
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    created_files: list[str] = []
    for src in sorted(SKELETON_DIR.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(SKELETON_DIR)
        if any(part in SKIP_PARTS for part in rel.parts) or src.suffix in SKIP_SUFFIXES:
            continue
        if rel.parts[0] == "terraform" and not terraform_enabled:
            continue
        rel_posix = rel.as_posix()
        dst = output_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        template = env.get_template(rel_posix)
        rendered = template.render(values=values)
        dst.write_text(rendered, encoding="utf-8")
        created_files.append(rel_posix)
    return created_files


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """Return empty 204 for favicon requests."""
    return Response(status_code=204)


@app.get("/healthcheck")
def healthcheck() -> dict[str, Any]:
    """Portal liveness and non-sensitive authentication status endpoint."""
    env_name = _portal_environment()
    auth_info = oidc_auth.auth_mode_status()
    return {
        "status": "ok",
        "portal": env_name,
        "environment": env_name,
        "auth_mode": auth_info["mode"],
        "production_mode": auth_info["production_mode"],
        "oidc_configured": auth_info["oidc_configured"],
    }


@app.get("/auth/login", name="auth_login")
def auth_login(request: Request) -> Response:
    """Redirect browser user to Keycloak OIDC Authorization Endpoint with PKCE."""
    return oidc_auth.build_login_redirect(request)


@app.get("/auth/callback", name="auth_callback")
def auth_callback(request: Request) -> Response:
    """Exchange OIDC authorization code for verified tokens and establish HttpOnly session."""
    return oidc_auth.handle_oidc_callback(request)


@app.api_route("/auth/logout", methods=["GET", "POST"], name="auth_logout")
def auth_logout(request: Request) -> Response:
    """Terminate local OIDC session and optionally trigger IdP RP-initiated logout."""
    return oidc_auth.handle_logout(request)


@app.get("/auth/me")
def auth_me(request: Request) -> JSONResponse:
    """Return current authenticated caller identity, roles, and auth posture (never leaks tokens)."""
    return JSONResponse(oidc_auth.resolve_optional_principal(request))


@app.get("/api/catalog")
def get_catalog(strict: bool = False) -> JSONResponse:
    """Return developer catalog combining static YAML metadata and live runtime telemetry."""
    catalog = _load_catalog()
    if strict:
        configured = [v for v in catalog["integrations"].values() if v.get("configured")]
        if configured and all(v.get("state") == live_catalog.STATE_UNAVAILABLE for v in configured):
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "All configured live catalog integrations are currently unavailable.",
                    **catalog,
                },
            )
    return JSONResponse(catalog)


@app.get("/api/catalog/{entity_name}")
def get_catalog_entity(entity_name: str) -> JSONResponse:
    """Return live status and metadata for a single catalog entity."""
    catalog = _load_catalog()
    for ent in catalog["entities"]:
        if (ent.get("metadata") or {}).get("name") == entity_name:
            return JSONResponse(ent)
    raise HTTPException(status_code=404, detail=f"Catalog entity '{entity_name}' not found")


async def _raw_scaffold_form(request: Request) -> FormData:
    """Expose raw parsed form fields so explicit empty strings (`\"\"`) trigger validation errors."""
    return await request.form()


@app.post("/api/scaffold")
def scaffold_service(
    request: Request,
    raw_form: Annotated[FormData, Depends(_raw_scaffold_form)],
    service_name: str = Form(...),
    team_name: str = Form("mlops"),
    environment: str = Form("dev"),
    aws_region: str = Form("ap-south-1"),
    application_type: str = Form("inference-api"),
    cpu_limit: str = Form(resource_limits.DEFAULT_CPU_LIMIT),
    memory_limit: str = Form(resource_limits.DEFAULT_MEMORY_LIMIT),
    cpu_request: str | None = Form(None),
    memory_request: str | None = Form(None),
    deployment_strategy: str = Form("canary"),
    enable_s3_bucket: str = Form("true"),
    s3_noncurrent_expiration_days: int = Form(90),
    enable_ecr_repository: str = Form("true"),
    enable_iam_role: str = Form("true"),
    iam_permission_profile: str = Form("read-only-artifacts"),
    aws_account_id: str = Form(""),
    owner_email: str = Form("mlops@atlasidp.internal"),
    cost_center: str = Form("CC-MLOPS-001"),
    overwrite: str = Form("false"),
    init_git: str = Form("true"),
) -> JSONResponse:
    """Render the MLOps service skeleton (and optional Terraform module config) into a repository directory."""
    principal = require_scaffold_access(request)
    _enforce_rate_limit(request)

    if not re.fullmatch(r"[a-z0-9-]+", service_name) or len(service_name) > 40:
        raise HTTPException(
            status_code=400,
            detail="service_name must match ^[a-z0-9-]+$ and be at most 40 characters",
        )
    if not re.fullmatch(r"[a-z0-9-]+", team_name) or len(team_name) > 40:
        raise HTTPException(
            status_code=400,
            detail="team_name must match ^[a-z0-9-]+$ and be at most 40 characters",
        )
    if environment not in VALID_ENVIRONMENTS:
        raise HTTPException(
            status_code=400,
            detail="Invalid environment: allowed values are dev, staging, production",
        )
    if (
        environment == "production"
        and "platform-admin" not in principal.get("roles", set())
        and (principal.get("authenticated") or not oidc_auth.is_demo_open_allowed())
    ):
        raise HTTPException(
            status_code=403,
            detail="RBAC denied: 'platform-admin' role required to scaffold production services.",
            headers={"X-Auth-Error": "FORBIDDEN_ROLE"},
        )
    if aws_region not in VALID_AWS_REGIONS:
        raise HTTPException(
            status_code=400,
            detail="Invalid aws_region: allowed regions are ap-south-1, ap-southeast-2",
        )
    if application_type not in VALID_APP_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Invalid application_type: allowed values are inference-api, batch-scoring",
        )
    if deployment_strategy not in VALID_STRATEGIES:
        raise HTTPException(
            status_code=400,
            detail="Invalid deployment_strategy: allowed values are canary, rolling",
        )
    if iam_permission_profile not in VALID_IAM_PROFILES:
        raise HTTPException(
            status_code=400,
            detail=(
                "Invalid iam_permission_profile: allowed values are "
                "read-only-artifacts, read-write-artifacts, minimal-metrics "
                "(privileged/wildcard policies are disallowed)"
            ),
        )
    cleaned_account_id = aws_account_id.strip()
    if cleaned_account_id and not re.fullmatch(r"\d{12}", cleaned_account_id):
        raise HTTPException(
            status_code=400,
            detail="aws_account_id must be a 12-digit AWS account ID or blank",
        )
    if s3_noncurrent_expiration_days < 7 or s3_noncurrent_expiration_days > 3650:
        raise HTTPException(
            status_code=400,
            detail="s3_noncurrent_expiration_days must be between 7 and 3650",
        )

    s3_enabled = _parse_bool(enable_s3_bucket, "enable_s3_bucket")
    ecr_enabled = _parse_bool(enable_ecr_repository, "enable_ecr_repository")
    iam_enabled = _parse_bool(enable_iam_role, "enable_iam_role")
    overwrite_enabled = _parse_bool(overwrite, "overwrite")
    git_enabled = _parse_bool(init_git, "init_git")
    terraform_enabled = s3_enabled or ecr_enabled or iam_enabled

    raw_cpu_limit = raw_form.get("cpu_limit", cpu_limit)
    raw_memory_limit = raw_form.get("memory_limit", memory_limit)
    raw_cpu_request = raw_form.get("cpu_request", cpu_request)
    raw_memory_request = raw_form.get("memory_request", memory_request)

    computed_resources = resource_limits.resolve_compute_resources(
        cpu_limit=raw_cpu_limit if isinstance(raw_cpu_limit, str) else "",
        memory_limit=raw_memory_limit if isinstance(raw_memory_limit, str) else "",
        cpu_request=(
            raw_cpu_request
            if raw_cpu_request is None or isinstance(raw_cpu_request, str)
            else ""
        ),
        memory_request=(
            raw_memory_request
            if raw_memory_request is None or isinstance(raw_memory_request, str)
            else ""
        ),
        environment=environment,
    )

    output_base = _get_output_base()
    output_dir = output_base / service_name
    if output_dir.exists() and not overwrite_enabled:
        raise HTTPException(
            status_code=409,
            detail=f"Service '{service_name}' already exists. Pass overwrite=true to overwrite existing scaffold.",
        )

    _enforce_cloud_storage_budget(output_base, output_dir)

    values: dict[str, Any] = {
        "service_name": service_name,
        "team_name": team_name,
        "environment": environment,
        "aws_region": aws_region,
        "application_type": application_type,
        "cpu_limit": computed_resources["cpu_limit"],
        "memory_limit": computed_resources["memory_limit"],
        "cpu_request": computed_resources["cpu_request"],
        "memory_request": computed_resources["memory_request"],
        "quota_requests_cpu": computed_resources["quota_requests_cpu"],
        "quota_limits_cpu": computed_resources["quota_limits_cpu"],
        "quota_requests_memory": computed_resources["quota_requests_memory"],
        "quota_limits_memory": computed_resources["quota_limits_memory"],
        "deployment_strategy": deployment_strategy,
        "enable_s3_bucket": s3_enabled,
        "s3_noncurrent_expiration_days": s3_noncurrent_expiration_days,
        "enable_ecr_repository": ecr_enabled,
        "enable_iam_role": iam_enabled,
        "iam_permission_profile": iam_permission_profile,
        "aws_account_id": cleaned_account_id,
        "owner_email": owner_email.strip() or "mlops@atlasidp.internal",
        "cost_center": cost_center.strip() or "CC-MLOPS-001",
    }
    created_files = _render_skeleton(values, output_dir)

    git_commit: str | None = None
    output_mode = "local-git"
    if git_enabled and not _is_cloud_runtime() and shutil.which("git") is not None:
        try:
            if not (output_dir / ".git").exists():
                subprocess.run(["git", "init", "-b", "main"], cwd=output_dir, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=output_dir, check=True, capture_output=True)
            status = subprocess.run(["git", "status", "--porcelain"], cwd=output_dir, check=True, capture_output=True, text=True)
            if status.stdout.strip():
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=AtlasIDP Scaffolder",
                        "-c",
                        "user.email=scaffolder@atlasidp.internal",
                        "commit",
                        "-m",
                        f"chore: scaffold {service_name} via AtlasIDP",
                    ],
                    cwd=output_dir,
                    check=True,
                    capture_output=True,
                )
            head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=output_dir, check=True, capture_output=True, text=True)
            git_commit = head.stdout.strip()
        except subprocess.CalledProcessError:
            output_mode = "local-no-git"
            git_commit = None
    elif git_enabled:
        output_mode = "cloud-ephemeral" if _is_cloud_runtime() else "local-no-git"
        git_commit = "cloud-ephemeral-preview" if _is_cloud_runtime() else None
    else:
        output_mode = "local-no-git"

    return JSONResponse(
        {
            "status": "created",
            "service_name": service_name,
            "output_dir": str(output_dir),
            "output_mode": output_mode,
            "files_created": len(created_files),
            "generated_files": created_files,
            "resources": {
                "cpu_request": computed_resources["cpu_request"],
                "memory_request": computed_resources["memory_request"],
                "cpu_limit": computed_resources["cpu_limit"],
                "memory_limit": computed_resources["memory_limit"],
            },
            "terraform_enabled": terraform_enabled,
            "requested_resources": {
                "s3_bucket": s3_enabled,
                "ecr_repository": ecr_enabled,
                "iam_role": iam_enabled,
                "iam_permission_profile": iam_permission_profile if iam_enabled else None,
            },
            "download_url": f"/api/scaffold/download/{service_name}.zip",
            "note": "Scaffold files generated without executing terraform apply. Review and approve Terraform plan separately.",
            "git_commit": git_commit,
            "catalog_entity": f"component:default/{service_name}",
            "actor": principal.get("subject"),
        }
    )


@app.get("/api/scaffold/download/{service_name}.zip")
def download_scaffold(
    service_name: str,
    request: Request,
) -> Response:
    """Download a scaffolded MLOps service directory as a portable ZIP archive."""
    require_scaffold_access(request)
    if not re.fullmatch(r"[a-z0-9-]+", service_name) or len(service_name) > 40:
        raise HTTPException(status_code=400, detail="Invalid service_name")

    service_dir = _get_output_base() / service_name
    if not service_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Scaffolded service '{service_name}' not found")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(service_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(service_dir)
            if ".git" in rel.parts:
                continue
            zf.write(file_path, arcname=f"{service_name}/{rel.as_posix()}")

    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{service_name}-scaffold.zip"',
        },
    )


@app.get("/", response_class=HTMLResponse)
def portal_home(request: Request) -> str:
    """Render the AtlasIDP Self-Service Developer Portal UI."""
    is_local_host = (request.url.hostname or "") in {"127.0.0.1", "localhost"} and not _is_cloud_runtime()
    if is_local_host:
        nav_links = (
            '<a href="http://127.0.0.1:3000" target="_blank">Grafana SLO Dashboard</a>'
            '<a href="http://127.0.0.1:9090" target="_blank">Prometheus</a>'
            f'<a href="{GITHUB_PAGES_URL}" target="_blank">Architecture Site</a>'
        )
    else:
        nav_links = (
            f'<a href="{GITHUB_PAGES_URL}" target="_blank">Architecture Site</a>'
            '<a href="/docs" target="_blank">API Docs</a>'
            '<a href="/health" target="_blank">Health</a>'
            '<a href="/metrics" target="_blank">Metrics</a>'
            f'<a href="{GITHUB_REPO_URL}" target="_blank">GitHub Repo</a>'
        )
    auth_state = oidc_auth.resolve_optional_principal(request)
    if auth_state.get("authenticated"):
        roles_str = ", ".join(auth_state.get("roles") or []) or "none"
        auth_banner = (
            f'<span class="badge badge-live">Signed in: {html.escape(str(auth_state.get("subject")))} '
            f'({html.escape(roles_str)})</span>'
            ' <a class="auth-btn" href="/auth/logout">Sign Out</a>'
        )
    elif auth_state.get("oidc_configured"):
        auth_banner = (
            f'<span class="badge badge-warn">Auth: {html.escape(str(auth_state.get("mode")))}</span>'
            ' <a class="auth-btn primary" href="/auth/login">Sign in with Keycloak (OIDC)</a>'
        )
    else:
        auth_banner = f'<span class="badge badge-warn">Auth Mode: {html.escape(str(auth_state.get("mode")))}</span>'

    catalog = _load_catalog()
    entities = catalog["entities"]
    rows = []
    badge_class_map = {
        "LIVE": "badge-live",
        "STALE": "badge-warn",
        "UNAVAILABLE": "badge-err",
        "STATIC": "badge-static",
    }
    for ent in entities:
        meta = ent.get("metadata", {})
        spec = ent.get("spec", {})
        status = ent.get("status", {})
        state = str(ent.get("status_state", "STATIC"))
        bcls = badge_class_map.get(state, "badge-static")
        if ent.get("kind") == "Component":
            runtime_info = (
                f"sync={status.get('sync_status', '-')} | "
                f"rollout={status.get('rollout_phase', '-')} | "
                f"pods={status.get('pods_ready', '-')}"
            )
            if status.get("slo_availability_pct") is not None:
                runtime_info += f" | avail={status.get('slo_availability_pct')}%"
        else:
            runtime_info = f"env={ent.get('environment', '-')} (YAML metadata)"
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(ent.get('kind', '')))}</td>"
            f"<td><strong>{html.escape(str(meta.get('name', '')))}</strong><br><small style='color:#94a3b8'>{html.escape(str(ent.get('environment', '-')))}</small></td>"
            f"<td>{html.escape(str(spec.get('type', '-')))}</td>"
            f"<td>{html.escape(str(ent.get('ownership', spec.get('owner', '-'))))}</td>"
            f"<td><span class='badge {bcls}'>{html.escape(state)}</span><br><small style='color:#94a3b8'>{html.escape(runtime_info)}</small></td>"
            "</tr>"
        )
    table_rows = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AtlasIDP Developer Portal</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 2rem; }}
    .container {{ max-width: 1180px; margin: 0 auto; }}
    header {{ display: flex; justify-content: space-between; align-items: center; gap: 1rem; border-bottom: 1px solid #334155; padding-bottom: 1rem; margin-bottom: 2rem; }}
    h1 {{ margin: 0; color: #38bdf8; }}
    .nav-links {{ display: flex; flex-wrap: wrap; gap: 0.75rem; align-items: center; }}
    .nav-links a {{ color: #93c5fd; text-decoration: none; }}
    .badge {{ display: inline-block; padding: 0.2rem 0.5rem; border-radius: 999px; font-size: 0.75rem; font-weight: 700; }}
    .badge-live {{ background: #064e3b; color: #6ee7b7; border: 1px solid #10b981; }}
    .badge-warn {{ background: #451a03; color: #fcd34d; border: 1px solid #f59e0b; }}
    .badge-err {{ background: #450a0a; color: #fca5a5; border: 1px solid #ef4444; }}
    .badge-static {{ background: #1e293b; color: #94a3b8; border: 1px solid #475569; }}
    .auth-btn {{ display: inline-block; padding: 0.35rem 0.75rem; border-radius: 6px; font-size: 0.85rem; font-weight: 600; border: 1px solid #38bdf8; color: #e0f2fe !important; }}
    .auth-btn.primary {{ background: #0284c7; border-color: #0284c7; color: #ffffff !important; }}
    .grid {{ display: grid; grid-template-columns: 1fr 1.25fr; gap: 2rem; }}
    .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 1.5rem; min-width: 0; }}
    .table-wrap {{ overflow-x: auto; }}
    label {{ display: block; margin-top: 0.75rem; font-size: 0.9rem; color: #cbd5e1; }}
    input, select {{ width: 100%; padding: 0.5rem; margin-top: 0.25rem; border-radius: 6px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; box-sizing: border-box; }}
    button {{ margin-top: 1.25rem; width: 100%; padding: 0.75rem; background: #0284c7; color: #fff; font-weight: 600; border: none; border-radius: 6px; cursor: pointer; }}
    button:hover {{ background: #0369a1; }}
    .download-btn {{ display: inline-block; margin-bottom: 0.5rem; color: #38bdf8; font-weight: 600; text-decoration: none; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
    th, td {{ text-align: left; padding: 0.5rem; border-bottom: 1px solid #334155; }}
    th {{ color: #38bdf8; }}
    pre {{ background: #020617; padding: 1rem; border-radius: 6px; overflow-x: auto; font-size: 0.85rem; }}
    fieldset {{ border: 1px solid #334155; border-radius: 8px; margin-top: 1rem; padding: 0.75rem 1rem; }}
    legend {{ color: #38bdf8; font-size: 0.85rem; padding: 0 0.4rem; }}
    @media (max-width: 768px) {{
      body {{ padding: 1rem; }}
      header {{ flex-direction: column; align-items: flex-start; gap: 0.75rem; }}
      .grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>AtlasIDP Developer Portal</h1>
        <small>Build once. Deploy anywhere. Recover automatically.</small>
        <div style="margin-top: 0.5rem;">{auth_banner}</div>
      </div>
      <div class="nav-links">
        {nav_links}
      </div>
    </header>
    <div class="grid">
      <section class="card">
        <h2>Create MLOps Service</h2>
        <form id="scaffold-form">
          <label for="service_name">Service Name</label>
          <input id="service_name" name="service_name" type="text" required pattern="[a-z0-9\\-]+" maxlength="40" placeholder="fraud-scoring-api" />
          <label for="team_name">Team Name</label>
          <select id="team_name" name="team_name">
            <option value="mlops">mlops</option>
            <option value="platform-engineering">platform-engineering</option>
            <option value="data-engineering">data-engineering</option>
            <option value="ml-research">ml-research</option>
          </select>
          <label for="environment">Environment</label>
          <select id="environment" name="environment">
            <option value="dev">dev</option>
            <option value="staging">staging</option>
            <option value="production">production</option>
          </select>
          <label for="aws_region">Primary AWS Region</label>
          <select id="aws_region" name="aws_region">
            <option value="ap-south-1">ap-south-1 (Mumbai)</option>
            <option value="ap-southeast-2">ap-southeast-2 (Sydney)</option>
          </select>
          <label for="application_type">Application Type</label>
          <select id="application_type" name="application_type">
            <option value="inference-api">inference-api</option>
            <option value="batch-scoring">batch-scoring</option>
          </select>
          <label for="cpu_limit">CPU Limit (100m–4000m or 1–4 cores)</label>
          <input id="cpu_limit" name="cpu_limit" type="text" required pattern="^(\\d+m|\\d+(?:\\.\\d+)?)$" title="Valid Kubernetes CPU quantity: 100m-4000m or 1-4" value="500m" />
          <label for="memory_limit">Memory Limit (128Mi–8192Mi using Mi or Gi)</label>
          <input id="memory_limit" name="memory_limit" type="text" required pattern="^\\d+(?:\\.\\d+)?(Mi|Gi)$" title="Valid Kubernetes binary memory quantity: Mi or Gi (128Mi-8192Mi)" value="512Mi" />
          <label for="deployment_strategy">Deployment Strategy</label>
          <select id="deployment_strategy" name="deployment_strategy">
            <option value="canary">canary</option>
            <option value="rolling">rolling</option>
          </select>
          <fieldset>
            <legend>AWS Terraform Resource Requests (Plan Only)</legend>
            <label for="enable_s3_bucket">Model Artifacts S3 Bucket (KMS)</label>
            <select id="enable_s3_bucket" name="enable_s3_bucket">
              <option value="true" selected>true (Create encrypted S3 bucket)</option>
              <option value="false">false (Skip S3 bucket)</option>
            </select>
            <label for="enable_ecr_repository">Private ECR Repository</label>
            <select id="enable_ecr_repository" name="enable_ecr_repository">
              <option value="true" selected>true (Create private ECR repo)</option>
              <option value="false">false (Skip ECR repo)</option>
            </select>
            <label for="enable_iam_role">Workload IAM Role (IRSA / Pod Identity)</label>
            <select id="enable_iam_role" name="enable_iam_role">
              <option value="true" selected>true (Create least-privilege role)</option>
              <option value="false">false (Skip IAM role)</option>
            </select>
            <label for="iam_permission_profile">IAM Permission Profile</label>
            <select id="iam_permission_profile" name="iam_permission_profile">
              <option value="read-only-artifacts" selected>read-only-artifacts</option>
              <option value="read-write-artifacts">read-write-artifacts</option>
              <option value="minimal-metrics">minimal-metrics</option>
            </select>
            <label for="owner_email">Owner Email Tag</label>
            <input id="owner_email" name="owner_email" type="text" value="mlops@atlasidp.internal" />
            <label for="cost_center">Cost Center Tag</label>
            <input id="cost_center" name="cost_center" type="text" value="CC-MLOPS-001" />
            <label for="overwrite">Overwrite Existing Scaffold</label>
            <select id="overwrite" name="overwrite">
              <option value="false" selected>false (Reject duplicate with 409)</option>
              <option value="true">true (Replace existing files)</option>
            </select>
          </fieldset>
          <label for="api_token">Bearer JWT / API Token (Optional if signed in via OIDC)</label>
          <input id="api_token" type="password" placeholder="Uses OIDC session cookie if signed in" autocomplete="off" />
          <button type="submit">Create Service</button>
        </form>
        <div id="result-box" style="margin-top: 1rem;"></div>
      </section>
      <section class="card">
        <h2>Software Catalog ({len(entities)} Entities — {html.escape(str(catalog['catalog_state']))})</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Kind</th><th>Name</th><th>Type</th><th>Owner</th><th>Status / Runtime</th></tr></thead>
            <tbody id="catalog-body">{table_rows}</tbody>
          </table>
        </div>
      </section>
    </div>
    <div class="card" style="margin-top: 2rem;">
      <h2>Live MLOps Inference API Tester (<code>POST /predict</code>)</h2>
      <p style="color: #94a3b8; font-size: 0.9rem;">Test authenticated model scoring and Prometheus metric instrumentation directly against this deployment.</p>
      <div style="display: flex; gap: 0.75rem; flex-wrap: wrap; align-items: end;">
        <div style="flex: 1; min-width: 240px;">
          <label for="predict-features">Feature Vector (JSON array)</label>
          <input id="predict-features" type="text" value="[0.8, 0.5, 0.2]" />
        </div>
        <button id="predict-btn" type="button" style="width: auto; margin-top: 0; padding: 0.6rem 1.25rem;">Run /predict</button>
      </div>
      <div id="predict-box" style="margin-top: 1rem;"></div>
    </div>
  </div>
  <script>
    function authHeaders(extra = {{}}) {{
      const token = (document.getElementById("api_token")?.value || "").trim();
      return token ? Object.assign({{}}, extra, {{ "Authorization": `Bearer ${{token}}` }}) : extra;
    }}
    const form = document.getElementById("scaffold-form");
    form.addEventListener("submit", async (e) => {{
      e.preventDefault();
      const body = new URLSearchParams(new FormData(form));
      const res = await fetch("/api/scaffold", {{ method: "POST", credentials: "same-origin", headers: authHeaders(), body }});
      const data = await res.json();
      const box = document.getElementById("result-box");
      if (res.ok) {{
        const dlLink = data.download_url ? `<a class="download-btn" id="dl-archive-link" href="${{data.download_url}}">Download Scaffold Archive (.zip)</a>` : "";
        box.innerHTML = `${{dlLink}}<pre id="scaffold-result">${{JSON.stringify(data, null, 2)}}</pre>`;
        const dlEl = document.getElementById("dl-archive-link");
        if (dlEl) {{
          dlEl.addEventListener("click", async (ev) => {{
            const tok = (document.getElementById("api_token")?.value || "").trim();
            if (!tok) return;
            ev.preventDefault();
            const zipRes = await fetch(data.download_url, {{ credentials: "same-origin", headers: authHeaders() }});
            if (!zipRes.ok) return;
            const blob = await zipRes.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = `${{data.service_name}}-scaffold.zip`;
            a.click();
            URL.revokeObjectURL(url);
          }});
        }}
        const catRes = await fetch("/api/catalog", {{ credentials: "same-origin" }});
        const catData = await catRes.json();
        document.querySelector("section:nth-child(2) h2").textContent = `Software Catalog (${{catData.count}} Entities — ${{catData.catalog_state}})`;
      }} else {{
        box.innerHTML = `<pre id="scaffold-error">${{JSON.stringify(data, null, 2)}}</pre>`;
      }}
    }});
    const predictBtn = document.getElementById("predict-btn");
    if (predictBtn) {{
      predictBtn.addEventListener("click", async () => {{
        const pBox = document.getElementById("predict-box");
        try {{
          const features = JSON.parse(document.getElementById("predict-features").value);
          const res = await fetch("/predict", {{
            method: "POST",
            credentials: "same-origin",
            headers: authHeaders({{ "Content-Type": "application/json" }}),
            body: JSON.stringify({{ features }}),
          }});
          const data = await res.json();
          pBox.innerHTML = `<pre>${{JSON.stringify(data, null, 2)}}</pre>`;
        }} catch (err) {{
          pBox.innerHTML = `<pre>${{String(err)}}</pre>`;
        }}
      }});
    }}
  </script>
</body>
</html>"""


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "7007"))
    uvicorn.run(app, host="127.0.0.1", port=port)
